"""
Pikap - Kitaplık Sağlığı Paneli (Library Health View)
Genel sağlık skoru (0-100), kayıp dosyalar, kopyalar, eksik kapaklar,
düşük kalite/şişirilmiş dosyalar, toplu dosya adından etiket düzeltme (Önizleme + Geri Al)
ve analiz edilmemiş şarkılar.
"""

import os
import re
import uuid
import socket
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QGridLayout, QDialog, QTableWidget,
    QTableWidgetItem, QHeaderView, QMessageBox
)
from PySide6.QtGui import QPainter, QColor, QPen, QFont
from PySide6.QtCore import Qt, Signal, QRectF

from tagger import (
    clean_title_string,
    write_metadata_to_file,
    fetch_itunes_metadata,
    fetch_itunes_cover,
)
from i18n import get_language
from ui.theme import is_light_mode, colors as theme_colors


def is_internet_available() -> bool:
    try:
        s = socket.create_connection(("8.8.8.8", 53), timeout=1.2)
        s.close()
        return True
    except OSError:
        return False


def parse_clean_tags_from_filename(file_path: str) -> Tuple[str, str, str]:
    """'Michael_Jackson_-_You_Rock_(mp3.pm)' gibi dosya adlarından temiz başlık/sanatçı çıkarır."""
    stem = Path(file_path).stem
    stem = stem.replace("_", " ").strip()
    stem = re.sub(r"\((?:mp3\.pm|www\.[^)]+|official[^)]*|audio|lyrics|hd|hq)\)", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"\[(?:mp3\.pm|www\.[^\]]+|official[^\]]*|hd|hq)\]", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"\s+", " ", stem).strip(" -_")

    if " - " in stem:
        parts = stem.split(" - ", 1)
        artist = clean_title_string(parts[0].strip()) or "Bilinmeyen Sanatçı"
        title = clean_title_string(parts[1].strip()) or stem
        return title, artist, ""
    return clean_title_string(stem) or stem, "Bilinmeyen Sanatçı", ""


class CircularScoreWidget(QWidget):
    """Üstte 0-100 dairesel kitaplık sağlık skoru göstergesi."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(116, 116)
        self._score: int = 100
        self._accent: QColor = QColor("#10B981")

    def set_score(self, score: int):
        self._score = max(0, min(100, int(score)))
        if self._score >= 85:
            self._accent = QColor("#10B981")
        elif self._score >= 60:
            self._accent = QColor("#F59E0B")
        else:
            self._accent = QColor("#EF4444")
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(10, 10, self.width() - 20, self.height() - 20)

        p.setPen(QPen(QColor(255, 255, 255, 22), 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, 0, 360 * 16)

        span = int(-(self._score / 100.0) * 360 * 16)
        p.setPen(QPen(self._accent, 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, 90 * 16, span)

        p.setPen(QColor("#1C1C1E") if is_light_mode() else QColor("#FFFFFF"))
        p.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"{self._score}")


class BatchTagPreviewDialog(QDialog):
    """Dosya adından toplu etiket düzeltme önizleme ve onay penceresi."""

    def __init__(self, candidates: List[Dict[str, Any]], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Dosya Adından Toplu Etiket Düzeltme")
        self.setMinimumSize(740, 440)
        self.setStyleSheet("QDialog { background: #141416; color: #FFFFFF; }")
        self.candidates = candidates

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        lbl = QLabel(f"{len(candidates)} şarkı için dosya adından yeni etiket önerileri:")
        lbl.setStyleSheet("font-size: 13.5px; font-weight: 600; color: #E4E4E7;")
        layout.addWidget(lbl)

        table = QTableWidget(len(candidates), 4, self)
        table.setHorizontalHeaderLabels(["Dosya", "Mevcut Başlık / Sanatçı", "Yeni Başlık", "Yeni Sanatçı"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setStyleSheet("""
            QTableWidget { background: #1B1B1F; color: #F5F5F7; border: 1px solid rgba(255,255,255,0.08); border-radius: 8px; }
            QHeaderView::section { background: #232328; color: #A1A1AA; border: none; padding: 6px; font-weight: 600; }
        """)
        for row, item in enumerate(candidates):
            table.setItem(row, 0, QTableWidgetItem(Path(item["file_path"]).name))
            table.setItem(row, 1, QTableWidgetItem(f"{item['old_title']} — {item['old_artist']}"))
            table.setItem(row, 2, QTableWidgetItem(item["new_title"]))
            table.setItem(row, 3, QTableWidgetItem(item["new_artist"]))
        layout.addWidget(table, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("İptal")
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("background: #232328; color: #A1A1AA; border-radius: 8px; padding: 8px 18px; border: none;")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        btn_apply = QPushButton("Uygula ve Dosyalara Yaz")
        btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_apply.setStyleSheet("background: #FF4D5E; color: #FFFFFF; font-weight: 700; border-radius: 8px; padding: 8px 18px; border: none;")
        btn_apply.clicked.connect(self.accept)
        btn_row.addWidget(btn_apply)
        layout.addLayout(btn_row)


class LibraryHealthView(QWidget):
    """Kitaplık Sağlığı Analiz ve Tek Tıkla Onarım Paneli."""

    review_songs_requested = Signal(str, list)  # (title, songs)
    open_duplicates_requested = Signal()
    find_covers_requested = Signal()
    enqueue_analysis_requested = Signal(list)
    tags_batch_updated = Signal()

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 12, 28, 20)
        root.setSpacing(16)

        # Üst Skor Kartı
        hero = QFrame(self)
        hero.setStyleSheet("""
            QFrame {
                background: #18181C;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 16px;
            }
        """)
        h_lay = QHBoxLayout(hero)
        h_lay.setContentsMargins(24, 18, 24, 18)
        h_lay.setSpacing(20)

        self.score_widget = CircularScoreWidget(hero)
        h_lay.addWidget(self.score_widget)

        info_col = QVBoxLayout()
        info_col.setSpacing(4)
        self.lbl_health_title = QLabel("Kitaplık Sağlığı", hero)
        self.lbl_health_title.setStyleSheet("font-size: 20px; font-weight: 800; color: #FFFFFF; border: none; background: transparent;")
        info_col.addWidget(self.lbl_health_title)

        self.lbl_health_sub = QLabel("Koleksiyonunuz taranıyor…", hero)
        self.lbl_health_sub.setStyleSheet("font-size: 13px; color: #A1A1AA; border: none; background: transparent;")
        self.lbl_health_sub.setWordWrap(True)
        info_col.addWidget(self.lbl_health_sub)
        h_lay.addLayout(info_col, stretch=1)

        self.btn_undo_tags = QPushButton("Son Etiket Düzeltmesini Geri Al", hero)
        self.btn_undo_tags.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_undo_tags.setStyleSheet("QPushButton { background: #232328; color: #F59E0B; border: 1px solid rgba(245,158,11,0.35); border-radius: 8px; padding: 8px 14px; font-weight: 600; font-size: 12px; } QPushButton:hover { background: rgba(245,158,11,0.16); }")
        self.btn_undo_tags.clicked.connect(self._undo_last_tag_batch)
        self.btn_undo_tags.setVisible(False)
        h_lay.addWidget(self.btn_undo_tags)

        btn_refresh = QPushButton("Yeniden Tara", hero)
        btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_refresh.setStyleSheet("QPushButton { background: #232328; color: #FFFFFF; border: 1px solid rgba(255,255,255,0.12); border-radius: 8px; padding: 8px 14px; font-weight: 600; font-size: 12px; } QPushButton:hover { background: #2E2E36; }")
        btn_refresh.clicked.connect(self.refresh)
        h_lay.addWidget(btn_refresh)

        root.addWidget(hero)

        # Kartlar Alanı
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent; border: none;")

        self.cards_container = QWidget()
        self.cards_container.setStyleSheet("background: transparent;")
        self.cards_grid = QGridLayout(self.cards_container)
        self.cards_grid.setContentsMargins(0, 0, 0, 0)
        self.cards_grid.setSpacing(14)
        scroll.setWidget(self.cards_container)
        root.addWidget(scroll, stretch=1)

    def refresh(self):
        while self.cards_grid.count():
            it = self.cards_grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

        songs = self.db.get_songs()
        total = len(songs)
        analyses = self.db.get_all_song_analyses()

        missing_files = [s for s in songs if not s.get("file_path") or not os.path.exists(s["file_path"])]

        # Kopyalar (original_name + file_size veya title + artist)
        seen_keys = set()
        dup_songs = []
        for s in songs:
            k = ((s.get("title") or "").strip().lower(), (s.get("artist") or "").strip().lower())
            if k[0] and k in seen_keys:
                dup_songs.append(s)
            else:
                seen_keys.add(k)

        missing_covers = [s for s in songs if not s.get("cover_path") or not os.path.exists(s.get("cover_path", ""))]

        low_quality = []
        for s in songs:
            br = int(s.get("bitrate") or 0)
            a = analyses.get(s["id"])
            is_upscaled = bool(a and a.get("is_upscaled"))
            if (0 < br < 128) or is_upscaled:
                low_quality.append(s)

        bad_tags = []
        for s in songs:
            t_val = (s.get("title") or "").strip().lower()
            a_val = (s.get("artist") or "").strip().lower()
            if not t_val or not a_val or a_val in ("bilinmeyen sanatçı", "unknown artist") or "_" in t_val or "mp3.pm" in t_val:
                bad_tags.append(s)

        unanalyzed = self.db.get_unanalyzed_songs()

        # Sağlık Skoru (0-100)
        if total == 0:
            score = 100
        else:
            penalty = (
                len(missing_files) * 3.0
                + len(dup_songs) * 1.5
                + len(missing_covers) * 0.6
                + len(low_quality) * 0.8
                + len(bad_tags) * 0.8
                + len(unanalyzed) * 0.2
            )
            score = max(0, min(100, int(round(100.0 - (penalty / max(1, total)) * 45.0))))

        self.score_widget.set_score(score)
        is_en = (get_language() == "en")
        self.lbl_health_title.setText("Library Health" if is_en else "Kitaplık Sağlığı")
        self.lbl_health_sub.setText(
            f"{total} tracks scanned · Overall score: {score}/100" if is_en
            else f"{total} şarkı tarandı · Genel sağlık puanı: {score}/100"
        )
        self.btn_undo_tags.setVisible(self.db.has_tag_undo_history())

        online = is_internet_available()

        cards_spec = [
            (
                "Missing Files" if is_en else "Kayıp Dosyalar",
                len(missing_files),
                "Deleted or moved from disk" if is_en else "Diskten silinmiş veya taşınmış şarkılar",
                lambda: self.review_songs_requested.emit("Kayıp Şarkılar", missing_files),
                "Gözden geçir",
                None,
                True,
            ),
            (
                "Duplicates" if is_en else "Kopya Şarkılar",
                len(dup_songs),
                "Same title/artist or duplicate files" if is_en else "Aynı isim/sanatçıya sahip mükerrer kayıtlar",
                lambda: self.review_songs_requested.emit("Kopya Şarkılar", dup_songs),
                "Temizleyiciyi Aç",
                self.open_duplicates_requested.emit,
                True,
            ),
            (
                "Missing Covers" if is_en else "Eksik Kapaklar",
                len(missing_covers),
                "Tracks without embedded or local artwork" if is_en else "Albüm kapağı olmayan şarkılar",
                lambda: self.review_songs_requested.emit("Eksik Kapaklar", missing_covers),
                "Kapakları Bul" if online else "Çevrim dışı",
                self.find_covers_requested.emit if online else None,
                online,
            ),
            (
                "Low Quality / Upscaled" if is_en else "Düşük Kalite & Şişirilmiş",
                len(low_quality),
                "< 128 kbps or empty spectrum > 16 kHz" if is_en else "128 kbps altı veya 16 kHz üstü boş (şişirilmiş) dosyalar",
                lambda: self.review_songs_requested.emit("Düşük Kalite / Şişirilmiş", low_quality),
                None,
                None,
                True,
            ),
            (
                "Missing / Messy Tags" if is_en else "Eksik / Boş Etiketler",
                len(bad_tags),
                "Missing artist/title or messy filename tags" if is_en else "Eksik sanatçı/başlık veya dosya adından bozuk etiketler",
                lambda: self.review_songs_requested.emit("Eksik / Boş Etiketler", bad_tags),
                ("Auto-Enrich All" if is_en else "Tek Tıkla Zenginleştir") if online else ("Fix from filenames" if is_en else "Dosya adından düzelt"),
                (lambda: self._run_auto_enrich_metadata(bad_tags + missing_covers)) if online else (lambda: self._run_batch_filename_tag_fix(bad_tags)),
                (len(bad_tags) + (len(missing_covers) if online else 0)) > 0,
            ),
            (
                "Unanalyzed Tracks" if is_en else "Analiz Edilmemiş Şarkılar",
                len(unanalyzed),
                "Waiting for BPM, mood & waveform analysis" if is_en else "BPM, ruh hali ve dalga formu bekleyen şarkılar",
                lambda: self.review_songs_requested.emit("Analiz Edilmemiş Şarkılar", unanalyzed),
                "Analiz kuyruğuna ekle",
                lambda: self.enqueue_analysis_requested.emit(unanalyzed),
                len(unanalyzed) > 0,
            ),
        ]

        for idx, (title, count, desc, on_review, fix_label, on_fix, fix_enabled) in enumerate(cards_spec):
            card = self._build_health_card(title, count, desc, on_review, fix_label, on_fix, fix_enabled)
            self.cards_grid.addWidget(card, idx // 2, idx % 2)

    def _build_health_card(self, title: str, count: int, desc: str,
                           on_review, fix_label: Optional[str], on_fix, fix_enabled: bool) -> QFrame:
        tc = theme_colors()
        card = QFrame(self.cards_container)
        card.setStyleSheet(f"""
            QFrame {{
                background: {tc['bg_card']};
                border: 1px solid {tc['border']};
                border-radius: 12px;
            }}
        """)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)

        top = QHBoxLayout()
        lbl_t = QLabel(title, card)
        lbl_t.setStyleSheet("font-size: 15px; font-weight: 700; color: #FFFFFF; border: none; background: transparent;")
        top.addWidget(lbl_t)
        top.addStretch()

        badge_col = "#10B981" if count == 0 else "#F59E0B"
        lbl_cnt = QLabel(str(count), card)
        lbl_cnt.setStyleSheet(f"background: rgba(255,255,255,0.08); color: {badge_col}; font-weight: 800; font-size: 13px; padding: 2px 10px; border-radius: 10px; border: none;")
        top.addWidget(lbl_cnt)
        lay.addLayout(top)

        lbl_d = QLabel(desc, card)
        lbl_d.setStyleSheet("font-size: 12px; color: #A1A1AA; border: none; background: transparent;")
        lbl_d.setWordWrap(True)
        lay.addWidget(lbl_d)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        btn_rev = QPushButton("Gözden geçir", card)
        btn_rev.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rev.setEnabled(count > 0)
        btn_rev.setStyleSheet("QPushButton { background: #232328; color: #E4E4E7; border: 1px solid rgba(255,255,255,0.10); border-radius: 7px; padding: 6px 12px; font-size: 12px; font-weight: 600; } QPushButton:hover { background: #2E2E36; } QPushButton:disabled { color: #52525B; }")
        btn_rev.clicked.connect(on_review)
        btn_row.addWidget(btn_rev)

        if fix_label:
            btn_fix = QPushButton(fix_label, card)
            btn_fix.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_fix.setEnabled(fix_enabled and count > 0)
            btn_fix.setStyleSheet("QPushButton { background: rgba(255,77,94,0.16); color: #FF4D5E; border: 1px solid rgba(255,77,94,0.35); border-radius: 7px; padding: 6px 12px; font-size: 12px; font-weight: 700; } QPushButton:hover { background: rgba(255,77,94,0.28); color: #FFFFFF; } QPushButton:disabled { background: #232328; color: #52525B; border-color: rgba(255,255,255,0.06); }")
            if on_fix:
                btn_fix.clicked.connect(on_fix)
            btn_row.addWidget(btn_fix)

        btn_row.addStretch()
        lay.addLayout(btn_row)
        return card

    def _run_batch_filename_tag_fix(self, songs: List[Dict[str, Any]]):
        candidates = []
        for s in songs:
            fp = s.get("file_path") or ""
            if not fp or not os.path.exists(fp):
                continue
            nt, na, nal = parse_clean_tags_from_filename(fp)
            candidates.append({
                "song_id": s["id"],
                "file_path": fp,
                "old_title": s.get("title") or "",
                "old_artist": s.get("artist") or "",
                "old_album": s.get("album") or "",
                "new_title": nt,
                "new_artist": na,
                "new_album": nal or s.get("album") or "",
            })
        if not candidates:
            return
        dlg = BatchTagPreviewDialog(candidates, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            batch_id = str(uuid.uuid4())
            self.db.save_tag_undo_batch(batch_id, candidates)
            for c in candidates:
                write_metadata_to_file(c["file_path"], c["new_title"], c["new_artist"], c["new_album"])
                self.db.update_song_metadata(c["song_id"], c["new_title"], c["new_artist"], c["new_album"])
            self.tags_batch_updated.emit()
            self.refresh()
            QMessageBox.information(self, "Tamamlandı", f"{len(candidates)} şarkının etiketleri güncellendi.")

    def _run_auto_enrich_metadata(self, songs: List[Dict[str, Any]]):
        """Tek Tıkla Otomatik Kapak & Eksik Etiket Zenginleştirici (DB + ses dosyası)."""
        seen_ids = set()
        targets = []
        for s in songs:
            sid = s.get("id")
            if sid and sid not in seen_ids:
                seen_ids.add(sid)
                targets.append(s)
        if not targets:
            return
        updated = 0
        covers_dir = str(self.db.covers_dir)
        for s in targets[:80]:
            fp = s.get("file_path") or ""
            title = s.get("title") or Path(fp).stem
            artist = s.get("artist") or ""
            album = s.get("album") or ""
            meta = fetch_itunes_metadata(title, artist)
            new_title = (meta or {}).get("title") or title
            new_artist = (meta or {}).get("artist") or artist
            new_album = (meta or {}).get("album") or album
            cover_data = None
            cover_path = s.get("cover_path") or ""
            if not cover_path or not os.path.exists(cover_path):
                found_cov = fetch_itunes_cover(new_title, new_artist, Path(covers_dir))
                if found_cov and os.path.exists(found_cov):
                    cover_path = found_cov
                    self.db.update_song_cover(s["id"], cover_path)
                    try:
                        cover_data = Path(cover_path).read_bytes()
                    except OSError:
                        cover_data = None
            if (meta and (new_title != title or new_artist != artist or new_album != album)) or cover_data:
                if fp and os.path.exists(fp):
                    write_metadata_to_file(fp, new_title, new_artist, new_album, cover_data=cover_data)
                self.db.update_song_metadata(s["id"], new_title, new_artist, new_album)
                updated += 1
        self.tags_batch_updated.emit()
        self.refresh()
        is_en = (get_language() == "en")
        QMessageBox.information(
            self,
            "Enrichment Complete" if is_en else "Zenginleştirme Tamamlandı",
            f"{updated} tracks enriched with metadata/covers." if is_en else f"{updated} şarkının eksik etiket ve kapakları güncellendi.",
        )

    def _undo_last_tag_batch(self):
        entries = self.db.pop_last_tag_undo_batch()
        if not entries:
            return
        for e in entries:
            s = self.db.get_song_by_id(e["song_id"])
            if s:
                fp = s.get("file_path") or ""
                if fp and os.path.exists(fp):
                    write_metadata_to_file(fp, e["old_title"], e["old_artist"], e["old_album"])
                self.db.update_song_metadata(e["song_id"], e["old_title"], e["old_artist"], e["old_album"])
        self.tags_batch_updated.emit()
        self.refresh()
        QMessageBox.information(self, "Geri Alındı", f"{len(entries)} şarkının eski etiketleri geri yüklendi.")
