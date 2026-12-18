"""
Pikap - Otomatik Klasör İzleme ve Hızlı Arka Plan Senkronizasyonu (Folder Watcher)
Kullanıcının seçtiği müzik klasörlerini arayüzü dondurmadan arka planda tarar,
yeni eklenen şarkıları otomatik algılar ve gerçek zamanlı izler.
"""

import os
import threading
from pathlib import Path
from typing import List, Set, Tuple
from PySide6.QtCore import QObject, Signal, QFileSystemWatcher, QTimer

from tagger import is_supported_file


class FolderWatcherManager(QObject):
    """QFileSystemWatcher + arka plan başlangıç senkronizasyonu destekli klasör izleyici."""

    new_files_detected = Signal(list)
    startup_sync_completed = Signal(int, int)  # (yeni_aday_sayisi, kayip_dosya_sayisi)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self._syncing: bool = False
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self._on_dir_changed)

        self._pending_dirs: set[str] = set()
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(1200)
        self._debounce.timeout.connect(self._scan_pending_dirs)

        self.refresh_watches()

    def refresh_watches(self):
        """Veritabanındaki izlenen klasörleri (ve alt klasörleri) izlemeye alır."""
        existing = self._watcher.directories()
        if existing:
            self._watcher.removePaths(existing)

        folders = self.db.get_watched_folders()
        to_watch: List[str] = []
        for root_dir in folders:
            if not os.path.isdir(root_dir):
                continue
            to_watch.append(root_dir)
            for r, dirs, _ in os.walk(root_dir):
                for d in dirs:
                    to_watch.append(os.path.join(r, d))
        if to_watch:
            self._watcher.addPaths(to_watch[:512])

    def start_background_sync(self):
        """Arayüzü dondurmadan izlenen klasörlerdeki yeni dosyaları ve kayıp kayıtları arka planda tarar."""
        if self._syncing:
            return
        self._syncing = True

        try:
            folders = list(self.db.get_watched_folders())
            songs = self.db.get_songs()
        except Exception:
            self._syncing = False
            return

        known_keys: Set[Tuple[str, int]] = set()
        known_paths: Set[str] = set()
        missing_count = 0

        for s in songs:
            fp = s.get("file_path") or ""
            oname = (s.get("original_name") or "").lower()
            fsize = int(s.get("file_size") or 0)
            if oname and fsize > 0:
                known_keys.add((oname, fsize))
            if fp:
                known_paths.add(os.path.normcase(os.path.abspath(fp)))

        def _worker():
            try:
                nonlocal missing_count
                for s in songs:
                    fp = s.get("file_path") or ""
                    if fp and not os.path.exists(fp):
                        missing_count += 1

                new_candidates: List[str] = []
                for folder in folders:
                    if not os.path.isdir(folder):
                        continue
                    for r, _, files in os.walk(folder):
                        for f in files:
                            full_p = os.path.join(r, f)
                            if not is_supported_file(full_p):
                                continue
                            norm_p = os.path.normcase(os.path.abspath(full_p))
                            if norm_p in known_paths:
                                continue
                            try:
                                sz = os.path.getsize(full_p)
                            except OSError:
                                continue
                            if (f.lower(), sz) in known_keys:
                                continue
                            new_candidates.append(full_p)

                if new_candidates:
                    self.new_files_detected.emit(new_candidates)
                self.startup_sync_completed.emit(len(new_candidates), missing_count)
            finally:
                self._syncing = False

        threading.Thread(target=_worker, daemon=True).start()

    def scan_all_watched(self):
        """Geriye dönük uyumluluk: arka plan senkronizasyonunu başlatır."""
        self.start_background_sync()

    def _on_dir_changed(self, path: str):
        self._pending_dirs.add(path)
        self._debounce.start()

    def _scan_pending_dirs(self):
        dirs = list(self._pending_dirs)
        self._pending_dirs.clear()
        collected: List[str] = []
        for d in dirs:
            if not os.path.isdir(d):
                continue
            for f in os.listdir(d):
                full_p = os.path.join(d, f)
                if os.path.isfile(full_p) and is_supported_file(full_p):
                    collected.append(full_p)
        if collected:
            self.new_files_detected.emit(collected)
        self.refresh_watches()
