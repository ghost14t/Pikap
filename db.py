"""
Pikap - Veritabanı ve Depolama Yönetimi
SQLite veritabanı, kitaplık klasörleri ve çalma listeleri / istatistiklerin yönetimi.
"""

import os
import sys
import sqlite3
import shutil
from pathlib import Path
from contextlib import contextmanager
from typing import List, Dict, Optional, Any


def tr_lower(text: Optional[str]) -> str:
    """Türkçe kurallarına uygun küçük harfe çevirme (İ->i, I->ı, Ş->ş, Ğ->ğ, Ü->ü, Ö->ö, Ç->ç)."""
    if not text:
        return ""
    return (
        str(text)
        .replace("İ", "i")
        .replace("I", "ı")
        .replace("Ş", "ş")
        .replace("Ğ", "ğ")
        .replace("Ü", "ü")
        .replace("Ö", "ö")
        .replace("Ç", "ç")
        .lower()
    )


_TR_ORDER = "0123456789abcçdefgğhıijklmnoöpqrsştuüvwxyz"
_TR_RANK = {ch: f"{idx:02d}" for idx, ch in enumerate(_TR_ORDER)}


def tr_sort_key(text: Optional[str]) -> str:
    """Türkçe alfabe sırasına göre (C-Ç-D, G-Ğ-H, I-İ-J, O-Ö-P, S-Ş-T, U-Ü-V) sıralama anahtarı üretir."""
    s = tr_lower(text).strip()
    if not s:
        return "zz"
    return "".join(_TR_RANK.get(ch, f"99{ord(ch):04x}") for ch in s[:80])


def get_exe_dir() -> Path:
    """Uygulamanın çalıştırıldığı ana dizini (EXE veya script klasörü) döndürür."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def is_portable_mode() -> bool:
    """Taşınabilir mod (portable.flag) aktif mi?"""
    return (get_exe_dir() / "portable.flag").exists()


def set_portable_mode(enabled: bool) -> Path:
    """Taşınabilir modu açar veya kapatır; aktif veri dizinini döndürür."""
    flag = get_exe_dir() / "portable.flag"
    if enabled:
        flag.write_text("portable=1\n", encoding="utf-8")
    elif flag.exists():
        flag.unlink()
    return get_app_dir()


def get_app_dir() -> Path:
    """
    İşletim sistemine uygun uygulama veri dizinini döndürür:
    Taşınabilir Mod: <exe_dir>/PikapData
    Windows: %APPDATA%/Pikap
    Linux/Mac: ~/.pikap
    """
    if is_portable_mode():
        base_dir = get_exe_dir() / "PikapData"
    elif sys.platform.startswith("win"):
        app_data = os.environ.get("APPDATA")
        if app_data:
            base_dir = Path(app_data) / "Pikap"
        else:
            base_dir = Path.home() / "AppData" / "Roaming" / "Pikap"
    else:
        base_dir = Path.home() / ".pikap"

    try:
        base_dir.mkdir(parents=True, exist_ok=True)
        (base_dir / "library").mkdir(parents=True, exist_ok=True)
        (base_dir / "covers").mkdir(parents=True, exist_ok=True)
        (base_dir / "logs").mkdir(parents=True, exist_ok=True)
        # Yazma iznini test et
        test_file = base_dir / ".perm_test"
        with open(test_file, "w") as f:
            f.write("ok")
        test_file.unlink()
        return base_dir
    except (PermissionError, OSError):
        fallback_dir = Path.home() / "Documents" / "Pikap"
        fallback_dir.mkdir(parents=True, exist_ok=True)
        (fallback_dir / "library").mkdir(parents=True, exist_ok=True)
        (fallback_dir / "covers").mkdir(parents=True, exist_ok=True)
        (fallback_dir / "logs").mkdir(parents=True, exist_ok=True)
        return fallback_dir


class Database:
    """SQLite veritabanı işlemlerini yürüten sınıf."""

    def __init__(self, db_path: Optional[Path] = None, app_dir: Optional[Path] = None):
        if app_dir:
            self.app_dir = app_dir
        elif db_path:
            self.app_dir = db_path.parent
        else:
            self.app_dir = get_app_dir()

        self.db_path = db_path or (self.app_dir / "pikap.db")
        self.library_dir = self.app_dir / "library"
        self.covers_dir = self.app_dir / "covers"
        self.library_dir.mkdir(parents=True, exist_ok=True)
        self.covers_dir.mkdir(parents=True, exist_ok=True)
        try:
            self._init_db()
        except sqlite3.OperationalError:
            # Salt okunur dizin hatası durumunda Belgeler/Pikap dizinine geç
            fallback_dir = Path.home() / "Documents" / "Pikap"
            self.app_dir = fallback_dir
            self.db_path = fallback_dir / "pikap.db"
            self.library_dir = fallback_dir / "library"
            self.covers_dir = fallback_dir / "covers"
            self.library_dir.mkdir(parents=True, exist_ok=True)
            self.covers_dir.mkdir(parents=True, exist_ok=True)
            (fallback_dir / "logs").mkdir(parents=True, exist_ok=True)
            self._init_db()

    @contextmanager
    def _get_connection(self):
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.create_function("tr_lower", 1, tr_lower)
        conn.create_function("tr_sort_key", 1, tr_sort_key)
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self):
        """Tabloları ve indeksleri oluşturur / günceller."""
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Şarkılar tablosu
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS songs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL,
                    album TEXT,
                    duration INTEGER DEFAULT 0,
                    file_path TEXT UNIQUE NOT NULL,
                    original_name TEXT NOT NULL,
                    file_size INTEGER NOT NULL,
                    cover_path TEXT,
                    favorite INTEGER DEFAULT 0,
                    play_count INTEGER DEFAULT 0,
                    last_played TIMESTAMP,
                    date_added TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    rating INTEGER DEFAULT 0,
                    year TEXT DEFAULT '',
                    genre TEXT DEFAULT '',
                    bitrate INTEGER DEFAULT 0
                );
            """)

            # Şema sürümü (schema_version) ve eski schema_migrations tablosu
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS schema_version (
                    version INTEGER PRIMARY KEY,
                    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)

            cursor.execute("SELECT COALESCE(MAX(version), 0) FROM schema_version;")
            recorded_ver = cursor.fetchone()[0] or 0

            # Numaralı migration adımları (eski veritabanları bozulmadan yükseltilir)
            if recorded_ver < 1:
                cursor.execute("PRAGMA table_info(songs);")
                cols = [col[1] for col in cursor.fetchall()]
                if "play_count" not in cols:
                    cursor.execute("ALTER TABLE songs ADD COLUMN play_count INTEGER DEFAULT 0;")
                if "last_played" not in cols:
                    cursor.execute("ALTER TABLE songs ADD COLUMN last_played TIMESTAMP;")
                if "rating" not in cols:
                    cursor.execute("ALTER TABLE songs ADD COLUMN rating INTEGER DEFAULT 0;")
                if "year" not in cols:
                    cursor.execute("ALTER TABLE songs ADD COLUMN year TEXT DEFAULT '';")
                if "genre" not in cols:
                    cursor.execute("ALTER TABLE songs ADD COLUMN genre TEXT DEFAULT '';")
                if "bitrate" not in cols:
                    cursor.execute("ALTER TABLE songs ADD COLUMN bitrate INTEGER DEFAULT 0;")
                if "track_number" not in cols:
                    cursor.execute("ALTER TABLE songs ADD COLUMN track_number INTEGER DEFAULT 0;")
                if "disc_number" not in cols:
                    cursor.execute("ALTER TABLE songs ADD COLUMN disc_number INTEGER DEFAULT 0;")
                cursor.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (1);")

            cursor.execute("PRAGMA user_version;")
            current_ver = cursor.fetchone()[0] or 0

            # İzlenen klasörler
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS watched_folders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    folder_path TEXT NOT NULL UNIQUE,
                    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)

            # Dinleme geçmişi (son 30 gün akıllı listesi için)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS play_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    song_id INTEGER NOT NULL,
                    played_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (song_id) REFERENCES songs(id) ON DELETE CASCADE
                );
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_play_history_date ON play_history(played_at);")

            if current_ver < 2:
                cursor.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES (1);")
                cursor.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES (2);")
                cursor.execute("PRAGMA user_version = 2;")

            # Şarkı Analizi ve Dalga Formu Tablosu (v3)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS song_analysis (
                    song_id INTEGER PRIMARY KEY,
                    file_path TEXT NOT NULL,
                    file_size INTEGER DEFAULT 0,
                    file_mtime REAL DEFAULT 0,
                    waveform BLOB,
                    bpm REAL,
                    musical_key TEXT,
                    energy REAL,
                    rhythm_var REAL,
                    brightness REAL,
                    loudness REAL,
                    is_upscaled INTEGER DEFAULT 0,
                    analyzed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (song_id) REFERENCES songs(id) ON DELETE CASCADE
                );
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_song_analysis_upscaled ON song_analysis(is_upscaled);")

            # Toplu Etiket Düzeltme Geri Alma Geçmişi (v3)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS tag_undo_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id TEXT NOT NULL,
                    song_id INTEGER NOT NULL,
                    old_title TEXT,
                    old_artist TEXT,
                    old_album TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_tag_undo_batch ON tag_undo_history(batch_id);")

            if current_ver < 3:
                cursor.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES (1);")
                cursor.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES (2);")
                cursor.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES (3);")
                cursor.execute("PRAGMA user_version = 3;")

            # Çalma Listeleri
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS playlists (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT DEFAULT '',
                    cover_path TEXT DEFAULT '',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cursor.execute("PRAGMA table_info(playlists);")
            pl_cols = [col[1] for col in cursor.fetchall()]
            if "description" not in pl_cols:
                cursor.execute("ALTER TABLE playlists ADD COLUMN description TEXT DEFAULT '';")
            if "cover_path" not in pl_cols:
                cursor.execute("ALTER TABLE playlists ADD COLUMN cover_path TEXT DEFAULT '';")
            if "pinned" not in pl_cols:
                cursor.execute("ALTER TABLE playlists ADD COLUMN pinned INTEGER DEFAULT 0;")

            # Takip Edilen Çevrim İçi Çalma Listeleri (Spotify / YouTube Follow & Sync)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS followed_playlists (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_url TEXT NOT NULL UNIQUE,
                    platform TEXT NOT NULL DEFAULT 'spotify',
                    title TEXT NOT NULL,
                    cover_url TEXT DEFAULT '',
                    known_signatures_json TEXT DEFAULT '[]',
                    track_count INTEGER DEFAULT 0,
                    last_synced TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)

            # Şarkı Bazlı Intro / Outro Kırpma (TrackTrimStore)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS track_trims (
                    song_id INTEGER PRIMARY KEY,
                    start_ms INTEGER DEFAULT 0,
                    end_ms INTEGER DEFAULT 0,
                    FOREIGN KEY (song_id) REFERENCES songs(id) ON DELETE CASCADE
                );
            """)

            # Çıkış Cihazına Özel Otomatik Ses Profili (Per-Device Audio Profile)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS device_audio_profiles (
                    device_id TEXT PRIMARY KEY,
                    device_name TEXT DEFAULT '',
                    eq_enabled INTEGER DEFAULT 0,
                    eq_preset TEXT DEFAULT 'Düz (Flat)',
                    eq_gains_json TEXT DEFAULT '[0,0,0,0,0,0,0,0,0,0]',
                    punch_enabled INTEGER DEFAULT 0,
                    bass_db REAL DEFAULT 0.0,
                    vocal_db REAL DEFAULT 0.0,
                    treble_db REAL DEFAULT 0.0,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)

            # Albüm içi açıklama/not tablosu
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS album_notes (
                    album_key TEXT PRIMARY KEY,
                    notes TEXT DEFAULT '',
                    disc_count INTEGER DEFAULT 0,
                    track_count INTEGER DEFAULT 0,
                    album_artist TEXT DEFAULT ''
                );
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS playlist_songs (
                    playlist_id INTEGER NOT NULL,
                    song_id INTEGER NOT NULL,
                    order_idx INTEGER DEFAULT 0,
                    PRIMARY KEY (playlist_id, song_id),
                    FOREIGN KEY (playlist_id) REFERENCES playlists(id) ON DELETE CASCADE,
                    FOREIGN KEY (song_id) REFERENCES songs(id) ON DELETE CASCADE
                );
            """)

            # Ayarlar tablosu
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );
            """)

            # İndeksler
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_title ON songs(title);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_artist ON songs(artist);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_album ON songs(album);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_favorite ON songs(favorite);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_date_added ON songs(date_added);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_play_count ON songs(play_count);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_dup ON songs(original_name, file_size);")

            conn.commit()

    def is_duplicate(self, original_name: str, file_size: int) -> bool:
        """Aynı isim ve boyutta şarkının kütüphanede olup olmadığını kontrol eder."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id FROM songs WHERE original_name = ? AND file_size = ? LIMIT 1;",
                (original_name, file_size)
            )
            return cursor.fetchone() is not None

    def add_song(self, title: str, artist: str, album: str, duration: int,
                 file_path: str, original_name: str, file_size: int,
                 cover_path: Optional[str] = None,
                 year: str = "", genre: str = "", bitrate: int = 0, rating: int = 0) -> Optional[int]:
        """Yeni bir şarkı kaydı ekler."""
        if self.is_duplicate(original_name, file_size):
            return None

        with self._get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("""
                    INSERT INTO songs (
                        title, artist, album, duration, file_path,
                        original_name, file_size, cover_path, favorite, play_count,
                        year, genre, bitrate, rating
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?);
                """, (
                    title.strip() or "Bilinmeyen Başlık",
                    artist.strip(),
                    album.strip(),
                    max(0, int(duration)),
                    str(file_path),
                    original_name,
                    int(file_size),
                    str(cover_path) if cover_path else None,
                    str(year or "").strip(),
                    str(genre or "").strip(),
                    max(0, int(bitrate or 0)),
                    max(0, min(5, int(rating or 0)))
                ))
                conn.commit()
                return cursor.lastrowid
            except sqlite3.IntegrityError:
                return None

    def get_songs(self, query: str = "", favorites_only: bool = False,
                  sort_by: str = "date_desc") -> List[Dict[str, Any]]:
        """Şarkı listesini döndürür."""
        sql = "SELECT * FROM songs WHERE 1=1"
        params = []

        if favorites_only:
            sql += " AND favorite = 1"

        if query.strip():
            esc_q = tr_lower(query.strip()).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            like_query = f"%{esc_q}%"
            sql += " AND (tr_lower(title) LIKE ? ESCAPE '\\' OR tr_lower(artist) LIKE ? ESCAPE '\\' OR tr_lower(COALESCE(album, '')) LIKE ? ESCAPE '\\')"
            params.extend([like_query, like_query, like_query])

        if sort_by == "title_asc":
            sql += " ORDER BY tr_sort_key(title) ASC"
        elif sort_by == "artist_asc":
            sql += " ORDER BY tr_sort_key(artist) ASC, tr_sort_key(title) ASC"
        elif sort_by == "duration_desc":
            sql += " ORDER BY duration DESC"
        elif sort_by == "play_count_desc":
            sql += " ORDER BY play_count DESC"
        elif sort_by == "last_played_desc":
            sql += " ORDER BY CASE WHEN last_played IS NULL THEN 1 ELSE 0 END ASC, last_played DESC, id DESC"
        else:
            sql += " ORDER BY date_added DESC, id DESC"

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]

    def get_song_by_id(self, song_id: int) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM songs WHERE id = ?;", (song_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def is_song_in_library(self, title: str, artist: str = "") -> bool:
        """DownloadDeduplicator kanonik imzası ile şarkının kitaplıkta bulunup bulunmadığını doğrular."""
        if not title:
            return False
        from downloader import DownloadDeduplicator
        return DownloadDeduplicator.is_in_library(self, title, artist)

    def toggle_favorite(self, song_id: int) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT favorite FROM songs WHERE id = ?;", (song_id,))
            row = cursor.fetchone()
            if not row:
                return False
            new_fav = 0 if row["favorite"] == 1 else 1
            cursor.execute("UPDATE songs SET favorite = ? WHERE id = ?;", (new_fav, song_id))
            conn.commit()
            return bool(new_fav)

    def delete_song(self, song_id: int, remove_file: bool = True) -> bool:
        song = self.get_song_by_id(song_id)
        if not song:
            return False

        file_path = song.get("file_path")
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM playlist_songs WHERE song_id = ?;", (song_id,))
            cursor.execute("DELETE FROM songs WHERE id = ?;", (song_id,))
            conn.commit()

        if remove_file and file_path and os.path.exists(file_path):
            try:
                if Path(file_path).resolve().is_relative_to(self.library_dir.resolve()):
                    os.remove(file_path)
            except (OSError, ValueError):
                pass
        return True

    def delete_songs(self, song_ids: List[int], remove_file: bool = True) -> int:
        count = 0
        for sid in song_ids:
            if self.delete_song(sid, remove_file):
                count += 1
        return count

    def record_song_played(self, song_id: int):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE songs
                SET play_count = play_count + 1,
                    last_played = CURRENT_TIMESTAMP
                WHERE id = ?;
            """, (song_id,))
            cursor.execute(
                "INSERT INTO play_history (song_id, played_at) VALUES (?, CURRENT_TIMESTAMP);",
                (song_id,),
            )
            conn.commit()

    def get_top_played_songs(self, limit: int = 15) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM songs
                WHERE play_count > 0
                ORDER BY play_count DESC, last_played DESC
                LIMIT ?;
            """, (limit,))
            return [dict(row) for row in cursor.fetchall()]

    def get_recent_played_songs(self, limit: int = 15) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM songs
                WHERE last_played IS NOT NULL
                ORDER BY last_played DESC
                LIMIT ?;
            """, (limit,))
            return [dict(row) for row in cursor.fetchall()]

    def get_recently_added_songs(self, limit: int = 15) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM songs
                ORDER BY date_added DESC, id DESC
                LIMIT ?;
            """, (limit,))
            return [dict(row) for row in cursor.fetchall()]

    def get_artists(self) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT
                    COALESCE(NULLIF(TRIM(artist), ''), 'Bilinmeyen Sanatçı') as artist_name,
                    COUNT(id) as song_count,
                    SUM(duration) as total_duration,
                    MAX(cover_path) as cover_path
                FROM songs
                GROUP BY tr_lower(artist_name)
                ORDER BY song_count DESC, tr_sort_key(artist_name) ASC;
            """)
            return [dict(row) for row in cursor.fetchall()]

    def get_albums(self) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT
                    COALESCE(NULLIF(TRIM(album), ''), 'Bilinmeyen Albüm') as album_name,
                    CASE
                        WHEN COUNT(DISTINCT tr_lower(NULLIF(TRIM(artist), ''))) > 1 THEN 'Çeşitli Sanatçılar'
                        ELSE COALESCE(NULLIF(TRIM(MAX(artist)), ''), 'Çeşitli Sanatçılar')
                    END as artist_name,
                    COUNT(id) as song_count,
                    SUM(duration) as total_duration,
                    MAX(cover_path) as cover_path
                FROM songs
                GROUP BY tr_lower(album_name)
                ORDER BY song_count DESC, tr_sort_key(album_name) ASC;
            """)
            return [dict(row) for row in cursor.fetchall()]

    def get_songs_by_artist(self, artist_name: str) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if not artist_name or artist_name in ("Bilinmeyen Sanatçı", "Çeşitli Sanatçılar", "Unknown Artist", "Various Artists"):
                cursor.execute("SELECT * FROM songs WHERE artist IS NULL OR TRIM(artist) = '' ORDER BY tr_sort_key(title) ASC;")
            else:
                cursor.execute("SELECT * FROM songs WHERE tr_lower(TRIM(artist)) = tr_lower(TRIM(?)) ORDER BY tr_sort_key(album) ASC, tr_sort_key(title) ASC;", (artist_name,))
            return [dict(row) for row in cursor.fetchall()]

    def get_songs_by_album(self, album_name: str) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if not album_name or album_name in ("Bilinmeyen Albüm", "Unknown Album"):
                cursor.execute("""
                    SELECT * FROM songs
                    WHERE album IS NULL OR TRIM(album) = '' OR tr_lower(TRIM(album)) = tr_lower('Bilinmeyen Albüm')
                    ORDER BY tr_sort_key(title) ASC;
                """)
            else:
                cursor.execute("""
                    SELECT * FROM songs
                    WHERE tr_lower(TRIM(album)) = tr_lower(TRIM(?))
                    ORDER BY CASE WHEN COALESCE(track_number, 0) > 0 THEN track_number ELSE 999999 END ASC, id ASC;
                """, (album_name,))
            return [dict(row) for row in cursor.fetchall()]

    def album_exists(self, album_name: str, exclude_album: Optional[str] = None) -> bool:
        cleaned = album_name.strip()
        if not cleaned:
            return False
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if exclude_album is not None:
                cursor.execute(
                    "SELECT 1 FROM songs WHERE tr_lower(TRIM(album)) = tr_lower(?) AND tr_lower(TRIM(album)) != tr_lower(?) LIMIT 1;",
                    (cleaned, exclude_album.strip())
                )
            else:
                cursor.execute("SELECT 1 FROM songs WHERE tr_lower(TRIM(album)) = tr_lower(?) LIMIT 1;", (cleaned,))
            return cursor.fetchone() is not None

    def get_distinct_genres(self) -> List[str]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT DISTINCT TRIM(genre) as g FROM songs WHERE genre IS NOT NULL AND TRIM(genre) != '' ORDER BY tr_sort_key(g) ASC;")
            return [row["g"] for row in cursor.fetchall()]

    def get_album_notes(self, album_name: str) -> Dict[str, Any]:
        key = album_name.strip().lower()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT notes, disc_count, track_count, album_artist FROM album_notes WHERE album_key = ?;", (key,))
            row = cursor.fetchone()
            if row:
                return dict(row)
            return {"notes": "", "disc_count": 0, "track_count": 0, "album_artist": ""}

    def set_album_notes(self, album_name: str, notes: str = "", disc_count: int = 0,
                        track_count: int = 0, album_artist: str = ""):
        key = album_name.strip().lower()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO album_notes (album_key, notes, disc_count, track_count, album_artist)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(album_key) DO UPDATE SET
                    notes = excluded.notes,
                    disc_count = excluded.disc_count,
                    track_count = excluded.track_count,
                    album_artist = excluded.album_artist;
            """, (key, notes, int(disc_count or 0), int(track_count or 0), album_artist.strip()))
            conn.commit()

    # ---------------------------------------------------------
    # Çalma Listeleri
    # ---------------------------------------------------------
    def create_playlist(self, name: str) -> Optional[int]:
        cleaned = name.strip()
        if not cleaned:
            return None
        with self._get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("INSERT INTO playlists (name) VALUES (?);", (cleaned,))
                conn.commit()
                return cursor.lastrowid
            except sqlite3.IntegrityError:
                return None

    def rename_playlist(self, playlist_id: int, new_name: str) -> bool:
        cleaned = new_name.strip()
        if not cleaned:
            return False
        with self._get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("UPDATE playlists SET name = ? WHERE id = ?;", (cleaned, playlist_id))
                conn.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    def delete_playlist(self, playlist_id: int) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM playlist_songs WHERE playlist_id = ?;", (playlist_id,))
            cursor.execute("DELETE FROM playlists WHERE id = ?;", (playlist_id,))
            conn.commit()
            return True

    def get_playlists(self) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT p.id, p.name, COALESCE(p.description, '') as description,
                       COALESCE(p.cover_path, '') as cover_path,
                       p.created_at, COUNT(ps.song_id) as song_count
                FROM playlists p
                LEFT JOIN playlist_songs ps ON p.id = ps.playlist_id
                GROUP BY p.id
                ORDER BY p.name ASC;
            """)
            return [dict(row) for row in cursor.fetchall()]

    def get_playlist_by_id(self, playlist_id: int) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT p.id, p.name, COALESCE(p.description, '') as description,
                       COALESCE(p.cover_path, '') as cover_path,
                       p.created_at, COUNT(ps.song_id) as song_count
                FROM playlists p
                LEFT JOIN playlist_songs ps ON p.id = ps.playlist_id
                WHERE p.id = ?
                GROUP BY p.id;
            """, (playlist_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def update_playlist_details(self, playlist_id: int, name: str, description: str = "",
                                cover_path: Optional[str] = None) -> bool:
        cleaned = name.strip()
        if not cleaned:
            return False
        with self._get_connection() as conn:
            cursor = conn.cursor()
            try:
                if cover_path is not None:
                    cursor.execute(
                        "UPDATE playlists SET name = ?, description = ?, cover_path = ? WHERE id = ?;",
                        (cleaned, description.strip(), cover_path, playlist_id)
                    )
                else:
                    cursor.execute(
                        "UPDATE playlists SET name = ?, description = ? WHERE id = ?;",
                        (cleaned, description.strip(), playlist_id)
                    )
                conn.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    def add_song_to_playlist(self, playlist_id: int, song_id: int) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            try:
                row = cursor.execute(
                    "SELECT COALESCE(MAX(order_idx), -1) + 1 AS next_idx FROM playlist_songs WHERE playlist_id = ?;",
                    (playlist_id,)
                ).fetchone()
                next_idx = int(row["next_idx"]) if row else 0
                cursor.execute(
                    "INSERT INTO playlist_songs (playlist_id, song_id, order_idx) VALUES (?, ?, ?);",
                    (playlist_id, song_id, next_idx)
                )
                conn.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    def add_songs_to_playlist_bulk(self, playlist_id: int, song_ids: List[int]) -> int:
        added = 0
        for sid in song_ids:
            if self.add_song_to_playlist(playlist_id, int(sid)):
                added += 1
        return added

    def reorder_playlist_songs(self, playlist_id: int, ordered_song_ids: List[int]):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            for idx, sid in enumerate(ordered_song_ids):
                cursor.execute(
                    "UPDATE playlist_songs SET order_idx = ? WHERE playlist_id = ? AND song_id = ?;",
                    (idx, playlist_id, int(sid))
                )
            conn.commit()

    def remove_from_playlist(self, playlist_id: int, song_id: int) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM playlist_songs WHERE playlist_id = ? AND song_id = ?;",
                (playlist_id, song_id)
            )
            conn.commit()
            return True

    def get_playlist_songs(self, playlist_id: int) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT s.* FROM songs s
                JOIN playlist_songs ps ON s.id = ps.song_id
                WHERE ps.playlist_id = ?
                ORDER BY ps.order_idx ASC, s.title ASC;
            """, (playlist_id,))
            return [dict(row) for row in cursor.fetchall()]

    def update_song_metadata(self, song_id: int, title: str, artist: str,
                             album: str, cover_path: Optional[str] = None):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if cover_path is not None:
                cursor.execute("""
                    UPDATE songs
                    SET title = ?, artist = ?, album = ?, cover_path = ?
                    WHERE id = ?;
                """, (title.strip(), artist.strip(), album.strip(), cover_path, song_id))
            else:
                cursor.execute("""
                    UPDATE songs
                    SET title = ?, artist = ?, album = ?
                    WHERE id = ?;
                """, (title.strip(), artist.strip(), album.strip(), song_id))
            conn.commit()

    def update_song_full_metadata(self, song_id: int, title: str, artist: str,
                                  album: str, year: str = "", genre: str = "",
                                  cover_path: Optional[str] = None,
                                  track_number: int = 0, disc_number: int = 0,
                                  clear_cover: bool = False):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if clear_cover:
                cursor.execute("""
                    UPDATE songs
                    SET title = ?, artist = ?, album = ?, year = ?, genre = ?,
                        cover_path = NULL, track_number = ?, disc_number = ?
                    WHERE id = ?;
                """, (
                    title.strip(), artist.strip(), album.strip(),
                    str(year or "").strip(), str(genre or "").strip(),
                    int(track_number or 0), int(disc_number or 0), song_id
                ))
            elif cover_path is not None:
                cursor.execute("""
                    UPDATE songs
                    SET title = ?, artist = ?, album = ?, year = ?, genre = ?,
                        cover_path = ?, track_number = ?, disc_number = ?
                    WHERE id = ?;
                """, (
                    title.strip(), artist.strip(), album.strip(),
                    str(year or "").strip(), str(genre or "").strip(),
                    cover_path, int(track_number or 0), int(disc_number or 0), song_id
                ))
            else:
                cursor.execute("""
                    UPDATE songs
                    SET title = ?, artist = ?, album = ?, year = ?, genre = ?,
                        track_number = ?, disc_number = ?
                    WHERE id = ?;
                """, (
                    title.strip(), artist.strip(), album.strip(),
                    str(year or "").strip(), str(genre or "").strip(),
                    int(track_number or 0), int(disc_number or 0), song_id
                ))
            conn.commit()

    # ---------------------------------------------------------
    # Ayarlar
    # ---------------------------------------------------------
    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM settings WHERE key = ?;", (key,))
            row = cursor.fetchone()
            return row["value"] if row else default

    def set_setting(self, key: str, value: Any):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value;
            """, (key, str(value)))
            conn.commit()

    # ---------------------------------------------------------
    # Puanlama (1-5 Yıldız), Kayıp Dosya & Dinleme Geçmişi
    # ---------------------------------------------------------
    def set_song_rating(self, song_id: int, rating: int):
        rating = max(0, min(5, int(rating)))
        with self._get_connection() as conn:
            conn.execute("UPDATE songs SET rating = ? WHERE id = ?;", (rating, song_id))
            conn.commit()

    def update_song_file_path(self, song_id: int, new_path: str):
        p = Path(new_path)
        size = p.stat().st_size if p.is_file() else 0
        with self._get_connection() as conn:
            conn.execute(
                "UPDATE songs SET file_path = ?, original_name = ?, file_size = ? WHERE id = ?;",
                (str(new_path), p.name, size, song_id),
            )
            conn.commit()

    def get_missing_songs(self) -> List[Dict[str, Any]]:
        """Diskten silinmiş veya taşınmış şarkıları döndürür."""
        return [s for s in self.get_songs() if not s.get("file_path") or not os.path.exists(s["file_path"])]

    def get_top_songs_last_30_days(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Son 30 günde en çok dinlenen şarkıları döndürür."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT s.*, COUNT(ph.id) AS recent_plays
                FROM songs s
                JOIN play_history ph ON s.id = ph.song_id
                WHERE ph.played_at >= datetime('now', '-30 days')
                GROUP BY s.id
                ORDER BY recent_plays DESC, s.play_count DESC
                LIMIT ?;
            """, (limit,))
            rows = [dict(row) for row in cursor.fetchall()]
            if not rows:
                # Eğer play_history henüz boşsa last_played >= 30 gün olanlardan getir
                cursor.execute("""
                    SELECT * FROM songs
                    WHERE last_played >= datetime('now', '-30 days') AND play_count > 0
                    ORDER BY play_count DESC
                    LIMIT ?;
                """, (limit,))
                rows = [dict(row) for row in cursor.fetchall()]
            return rows

    # ---------------------------------------------------------
    # İzlenen Klasörler
    # ---------------------------------------------------------
    def get_watched_folders(self) -> List[str]:
        with self._get_connection() as conn:
            rows = conn.execute("SELECT folder_path FROM watched_folders ORDER BY added_at ASC;").fetchall()
            return [r["folder_path"] for r in rows]

    def add_watched_folder(self, folder_path: str) -> bool:
        norm = str(Path(folder_path).resolve())
        with self._get_connection() as conn:
            try:
                conn.execute("INSERT INTO watched_folders (folder_path) VALUES (?);", (norm,))
                conn.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    def remove_watched_folder(self, folder_path: str):
        with self._get_connection() as conn:
            conn.execute("DELETE FROM watched_folders WHERE folder_path = ?;", (folder_path,))
            conn.commit()

    # ---------------------------------------------------------
    # Yedekleme / Geri Yükleme & M3U Çalma Listesi Desteği
    # ---------------------------------------------------------
    def export_backup(self, dest_zip_path: str) -> bool:
        """Veritabanı, ayarlar ve çalma listelerini tek bir .zip/.pikapbak dosyasına yedekler."""
        import zipfile
        import tempfile
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_db = Path(tmpdir) / "pikap.db"
                src_conn = sqlite3.connect(str(self.db_path))
                dst_conn = sqlite3.connect(str(tmp_db))
                src_conn.backup(dst_conn)
                dst_conn.close()
                src_conn.close()

                with zipfile.ZipFile(dest_zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                    zf.write(tmp_db, arcname="pikap.db")
            return True
        except Exception:
            return False

    def import_backup(self, src_zip_path: str) -> bool:
        """Yedek dosyasından veritabanını atomik olarak geri yükler."""
        import zipfile
        import tempfile
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                with zipfile.ZipFile(src_zip_path, "r") as zf:
                    if "pikap.db" not in zf.namelist():
                        return False
                    zf.extract("pikap.db", tmpdir)
                extracted_db = Path(tmpdir) / "pikap.db"
                src_conn = sqlite3.connect(str(extracted_db))
                dst_conn = sqlite3.connect(str(self.db_path))
                src_conn.backup(dst_conn)
                dst_conn.close()
                src_conn.close()
            self._init_db()
            return True
        except Exception:
            return False

    def export_m3u(self, playlist_id: int, dest_m3u_path: str) -> bool:
        """Çalma listesini standart .m3u8 formatında dışa aktarır."""
        songs = self.get_playlist_songs(playlist_id)
        try:
            with open(dest_m3u_path, "w", encoding="utf-8") as f:
                f.write("#EXTM3U\n")
                for s in songs:
                    dur_sec = max(0, int((s.get("duration") or 0) // 1000))
                    artist = s.get("artist") or "Sanatçı"
                    title = s.get("title") or "Başlık"
                    f.write(f"#EXTINF:{dur_sec},{artist} - {title}\n")
                    f.write(f"{s.get('file_path', '')}\n")
            return True
        except Exception:
            return False

    def import_m3u(self, src_m3u_path: str, playlist_name: Optional[str] = None) -> tuple[int, int]:
        """Bir .m3u/.m3u8 dosyasını okuyup çalma listesi ve kitaplığa ekler. (pl_id, eklenen_sayisi) döner."""
        p = Path(src_m3u_path)
        name = (playlist_name or p.stem).strip() or "İçe Aktarılan Liste"
        pl_id = self.create_playlist(name)
        if pl_id is None:
            with self._get_connection() as conn:
                row = conn.execute("SELECT id FROM playlists WHERE name = ?;", (name,)).fetchone()
                pl_id = row["id"] if row else None
        if not pl_id:
            return (0, 0)

        added = 0
        lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        base_dir = p.parent
        with self._get_connection() as conn:
            for line in lines:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                cand = Path(line)
                if not cand.is_absolute():
                    cand = (base_dir / cand).resolve()
                if cand.is_file():
                    row = conn.execute("SELECT id FROM songs WHERE file_path = ?;", (str(cand),)).fetchone()
                    if row:
                        if self.add_song_to_playlist(pl_id, row["id"]):
                            added += 1
        return (pl_id, added)

    # ---------------------------------------------------------
    # Şarkı Analizi, Dalga Formu & Geçersiz Kılma (v3)
    # ---------------------------------------------------------
    @staticmethod
    def _file_sig(file_path: str) -> tuple[int, float]:
        try:
            st = os.stat(file_path)
            return (int(st.st_size), float(st.st_mtime))
        except OSError:
            return (0, 0.0)

    def get_waveform(self, song_id: int) -> Optional[bytes]:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT waveform, file_path, file_size, file_mtime FROM song_analysis WHERE song_id = ?;",
                (song_id,)
            ).fetchone()
            if not row or not row["waveform"]:
                return None
            fp = row["file_path"]
            if fp and os.path.exists(fp):
                sz, mt = self._file_sig(fp)
                if sz != (row["file_size"] or 0) or abs(mt - (row["file_mtime"] or 0.0)) > 1.0:
                    return None
            return bytes(row["waveform"])

    def save_waveform(self, song_id: int, file_path: str, file_size: int, file_mtime: float, waveform: bytes):
        with self._get_connection() as conn:
            conn.execute("""
                INSERT INTO song_analysis (song_id, file_path, file_size, file_mtime, waveform)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(song_id) DO UPDATE SET
                    file_path = excluded.file_path,
                    file_size = excluded.file_size,
                    file_mtime = excluded.file_mtime,
                    waveform = excluded.waveform;
            """, (song_id, file_path, int(file_size), float(file_mtime), sqlite3.Binary(waveform)))
            conn.commit()

    def save_song_analysis(self, song_id: int, file_path: str, file_size: int, file_mtime: float, metrics: Dict[str, Any]):
        with self._get_connection() as conn:
            conn.execute("""
                INSERT INTO song_analysis (
                    song_id, file_path, file_size, file_mtime,
                    bpm, musical_key, energy, rhythm_var, brightness, loudness, is_upscaled, analyzed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(song_id) DO UPDATE SET
                    file_path = excluded.file_path,
                    file_size = excluded.file_size,
                    file_mtime = excluded.file_mtime,
                    bpm = excluded.bpm,
                    musical_key = excluded.musical_key,
                    energy = excluded.energy,
                    rhythm_var = excluded.rhythm_var,
                    brightness = excluded.brightness,
                    loudness = excluded.loudness,
                    is_upscaled = excluded.is_upscaled,
                    analyzed_at = CURRENT_TIMESTAMP;
            """, (
                song_id,
                file_path,
                int(file_size),
                float(file_mtime),
                metrics.get("bpm"),
                metrics.get("musical_key"),
                metrics.get("energy"),
                metrics.get("rhythm_var"),
                metrics.get("brightness"),
                metrics.get("loudness"),
                1 if metrics.get("is_upscaled") else 0,
            ))
            conn.commit()

    def get_song_analysis(self, song_id: int) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM song_analysis WHERE song_id = ?;", (song_id,)).fetchone()
            return dict(row) if row else None

    def get_all_song_analyses(self) -> Dict[int, Dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT song_id, file_path, file_size, file_mtime, bpm, musical_key, energy, rhythm_var, brightness, loudness, is_upscaled FROM song_analysis;"
            ).fetchall()
            return {int(r["song_id"]): dict(r) for r in rows}

    def get_upscaled_song_ids(self) -> set[int]:
        with self._get_connection() as conn:
            rows = conn.execute("SELECT song_id FROM song_analysis WHERE is_upscaled = 1;").fetchall()
            return {int(r["song_id"]) for r in rows}

    def get_unanalyzed_songs(self) -> List[Dict[str, Any]]:
        """Analizi eksik veya dosya yolu/boyut/tarih değişikliği nedeniyle geçersiz olmuş şarkıları döndürür."""
        songs = self.get_songs()
        analyses = self.get_all_song_analyses()
        pending = []
        for s in songs:
            fp = s.get("file_path") or ""
            if not fp or not os.path.exists(fp):
                continue
            a = analyses.get(s["id"])
            if not a or a.get("bpm") is None:
                pending.append(s)
                continue
            sz, mt = self._file_sig(fp)
            if a.get("file_path") != fp or int(a.get("file_size") or 0) != sz or abs(float(a.get("file_mtime") or 0.0) - mt) > 1.0:
                pending.append(s)
        return pending

    def get_analysis_counts(self) -> tuple[int, int]:
        with self._get_connection() as conn:
            total = conn.execute("SELECT COUNT(*) FROM songs;").fetchone()[0]
            analyzed = conn.execute("SELECT COUNT(*) FROM song_analysis WHERE bpm IS NOT NULL;").fetchone()[0]
            return (int(analyzed), int(total))

    # ---------------------------------------------------------
    # Ana Sayfa Nostalji & Keşif Şeritleri (v3)
    # ---------------------------------------------------------
    def get_on_this_day_last_year_songs(self, limit: int = 12) -> List[Dict[str, Any]]:
        """1 yıl önce (+/- 7 gün) en çok dinlenen şarkıları döndürür."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT s.*, COUNT(ph.id) AS year_ago_plays
                FROM songs s
                JOIN play_history ph ON s.id = ph.song_id
                WHERE ph.played_at BETWEEN datetime('now', '-372 days') AND datetime('now', '-358 days')
                GROUP BY s.id
                ORDER BY year_ago_plays DESC, s.play_count DESC
                LIMIT ?;
            """, (limit,))
            return [dict(row) for row in cursor.fetchall()]

    def get_forgotten_songs(self, limit: int = 12) -> List[Dict[str, Any]]:
        """En az 5 kez dinlenmiş ama son 90 günde çalınmamış şarkıları rastgele sırada döndürür."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM songs
                WHERE play_count >= 5
                  AND (last_played IS NULL OR last_played < datetime('now', '-90 days'))
                ORDER BY RANDOM()
                LIMIT ?;
            """, (limit,))
            return [dict(row) for row in cursor.fetchall()]

    # ---------------------------------------------------------
    # Toplu Etiket Düzeltme Geri Alma (Undo) (v3)
    # ---------------------------------------------------------
    def save_tag_undo_batch(self, batch_id: str, entries: List[Dict[str, Any]]):
        if not entries:
            return
        with self._get_connection() as conn:
            for e in entries:
                conn.execute("""
                    INSERT INTO tag_undo_history (batch_id, song_id, old_title, old_artist, old_album)
                    VALUES (?, ?, ?, ?, ?);
                """, (batch_id, e["song_id"], e.get("old_title", ""), e.get("old_artist", ""), e.get("old_album", "")))
            conn.commit()

    def pop_last_tag_undo_batch(self) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            row = conn.execute("SELECT batch_id FROM tag_undo_history ORDER BY id DESC LIMIT 1;").fetchone()
            if not row:
                return []
            bid = row["batch_id"]
            entries = [
                dict(r) for r in conn.execute(
                    "SELECT song_id, old_title, old_artist, old_album FROM tag_undo_history WHERE batch_id = ?;",
                    (bid,)
                ).fetchall()
            ]
            conn.execute("DELETE FROM tag_undo_history WHERE batch_id = ?;", (bid,))
            conn.commit()
            return entries

    def has_tag_undo_history(self) -> bool:
        with self._get_connection() as conn:
            row = conn.execute("SELECT 1 FROM tag_undo_history LIMIT 1;").fetchone()
            return row is not None

    # ---------------------------------------------------------
    # Takip Edilen Çalma Listeleri (Follow & Sync)
    # ---------------------------------------------------------
    def upsert_followed_playlist(self, source_url: str, platform: str, title: str,
                                 cover_url: str = "", signatures: Optional[List[str]] = None,
                                 track_count: int = 0) -> int:
        import json
        clean_url = (source_url or "").strip()
        sigs_json = json.dumps(list(signatures or []), ensure_ascii=False)
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO followed_playlists (source_url, platform, title, cover_url, known_signatures_json, track_count, last_synced)
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(source_url) DO UPDATE SET
                    title = excluded.title,
                    cover_url = CASE WHEN excluded.cover_url != '' THEN excluded.cover_url ELSE followed_playlists.cover_url END,
                    known_signatures_json = excluded.known_signatures_json,
                    track_count = excluded.track_count,
                    last_synced = CURRENT_TIMESTAMP;
            """, (clean_url, platform or "spotify", title.strip() or "Çalma Listesi", cover_url or "", sigs_json, int(track_count)))
            conn.commit()
            row = cur.execute("SELECT id FROM followed_playlists WHERE source_url = ?;", (clean_url,)).fetchone()
            return int(row["id"]) if row else 0

    def get_followed_playlists(self) -> List[Dict[str, Any]]:
        import json
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM followed_playlists ORDER BY last_synced DESC, id DESC;"
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["known_signatures"] = json.loads(d.get("known_signatures_json") or "[]")
                except Exception:
                    d["known_signatures"] = []
                out.append(d)
            return out

    def is_playlist_followed(self, source_url: str) -> bool:
        clean_url = (source_url or "").strip()
        if not clean_url:
            return False
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM followed_playlists WHERE source_url = ? LIMIT 1;",
                (clean_url,)
            ).fetchone()
            return row is not None

    def remove_followed_playlist(self, follow_id: int) -> bool:
        with self._get_connection() as conn:
            conn.execute("DELETE FROM followed_playlists WHERE id = ?;", (int(follow_id),))
            conn.commit()
            return True

    # ---------------------------------------------------------
    # Şarkı Bazlı Intro / Outro Kırpma (TrackTrimStore)
    # ---------------------------------------------------------
    def get_track_trim(self, song_id: int) -> tuple[int, int]:
        if not song_id:
            return (0, 0)
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT start_ms, end_ms FROM track_trims WHERE song_id = ?;",
                (int(song_id),)
            ).fetchone()
            if row:
                return (max(0, int(row["start_ms"] or 0)), max(0, int(row["end_ms"] or 0)))
            return (0, 0)

    def set_track_trim(self, song_id: int, start_ms: int, end_ms: int):
        s_ms = max(0, int(start_ms or 0))
        e_ms = max(0, int(end_ms or 0))
        with self._get_connection() as conn:
            if s_ms == 0 and e_ms == 0:
                conn.execute("DELETE FROM track_trims WHERE song_id = ?;", (int(song_id),))
            else:
                conn.execute("""
                    INSERT INTO track_trims (song_id, start_ms, end_ms)
                    VALUES (?, ?, ?)
                    ON CONFLICT(song_id) DO UPDATE SET
                        start_ms = excluded.start_ms,
                        end_ms = excluded.end_ms;
                """, (int(song_id), s_ms, e_ms))
            conn.commit()

    # ---------------------------------------------------------
    # Çıkış Cihazına Özel Otomatik Ses Profili (Per-Device Audio Profile)
    # ---------------------------------------------------------
    def get_device_audio_profile(self, device_id: str) -> Optional[Dict[str, Any]]:
        if not device_id:
            return None
        import json
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM device_audio_profiles WHERE device_id = ?;",
                (device_id,)
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            try:
                d["eq_gains"] = json.loads(d.get("eq_gains_json") or "[0,0,0,0,0,0,0,0,0,0]")
            except Exception:
                d["eq_gains"] = [0] * 10
            return d

    def save_device_audio_profile(self, device_id: str, device_name: str,
                                  eq_enabled: bool, eq_preset: str, eq_gains: List[int],
                                  punch_enabled: bool = False, bass_db: float = 0.0,
                                  vocal_db: float = 0.0, treble_db: float = 0.0):
        if not device_id:
            return
        import json
        with self._get_connection() as conn:
            conn.execute("""
                INSERT INTO device_audio_profiles (
                    device_id, device_name, eq_enabled, eq_preset, eq_gains_json,
                    punch_enabled, bass_db, vocal_db, treble_db, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(device_id) DO UPDATE SET
                    device_name = excluded.device_name,
                    eq_enabled = excluded.eq_enabled,
                    eq_preset = excluded.eq_preset,
                    eq_gains_json = excluded.eq_gains_json,
                    punch_enabled = excluded.punch_enabled,
                    bass_db = excluded.bass_db,
                    vocal_db = excluded.vocal_db,
                    treble_db = excluded.treble_db,
                    updated_at = CURRENT_TIMESTAMP;
            """, (
                device_id,
                str(device_name or ""),
                1 if eq_enabled else 0,
                str(eq_preset or "Düz (Flat)"),
                json.dumps([int(x) for x in (eq_gains or [0] * 10)][:10]),
                1 if punch_enabled else 0,
                float(bass_db or 0.0),
                float(vocal_db or 0.0),
                float(treble_db or 0.0),
            ))
            conn.commit()

    # ---------------------------------------------------------
    # Sabitlenen Çalma Listeleri (Pinned Playlists, maks 4)
    # ---------------------------------------------------------
    def toggle_playlist_pinned(self, playlist_id: int) -> bool:
        with self._get_connection() as conn:
            cur = conn.cursor()
            row = cur.execute("SELECT COALESCE(pinned, 0) AS p FROM playlists WHERE id = ?;", (int(playlist_id),)).fetchone()
            if not row:
                return False
            currently = bool(row["p"])
            if not currently:
                cnt_row = cur.execute("SELECT COUNT(*) AS c FROM playlists WHERE COALESCE(pinned, 0) = 1;").fetchone()
                if cnt_row and int(cnt_row["c"]) >= 4:
                    # En fazla 4 sabitlenmiş liste
                    return False
                cur.execute("UPDATE playlists SET pinned = 1 WHERE id = ?;", (int(playlist_id),))
                conn.commit()
                return True
            else:
                cur.execute("UPDATE playlists SET pinned = 0 WHERE id = ?;", (int(playlist_id),))
                conn.commit()
                return False

    def get_pinned_playlists(self) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute("""
                SELECT p.id, p.name, COALESCE(p.description, '') AS description,
                       COALESCE(p.cover_path, '') AS cover_path,
                       COALESCE(p.pinned, 0) AS pinned,
                       COUNT(ps.song_id) AS song_count
                FROM playlists p
                LEFT JOIN playlist_songs ps ON p.id = ps.playlist_id
                WHERE COALESCE(p.pinned, 0) = 1
                GROUP BY p.id
                ORDER BY p.id ASC
                LIMIT 4;
            """).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                covs = conn.execute("""
                    SELECT s.cover_path FROM songs s
                    JOIN playlist_songs ps ON s.id = ps.song_id
                    WHERE ps.playlist_id = ? AND s.cover_path IS NOT NULL AND s.cover_path != ''
                    ORDER BY ps.order_idx ASC, s.id ASC
                    LIMIT 4;
                """, (d["id"],)).fetchall()
                d["collage_covers"] = [c["cover_path"] for c in covs]
                out.append(d)
            return out

    def get_recent_history_songs(self, limit: int = 30) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute("""
                SELECT s.*, ph.played_at AS history_played_at
                FROM play_history ph
                JOIN songs s ON s.id = ph.song_id
                ORDER BY ph.played_at DESC, ph.id DESC
                LIMIT ?;
            """, (int(limit),)).fetchall()
            return [dict(r) for r in rows]

    # ---------------------------------------------------------
    # HomeLayoutStore (8 Özelleştirilebilir Ana Sayfa Bölümü)
    # ---------------------------------------------------------
    @staticmethod
    def default_home_layout() -> List[Dict[str, Any]]:
        return [
            {"id": "for_you", "title_tr": "Sizin İçin", "title_en": "For You", "visible": True},
            {"id": "personal_mix", "title_tr": "Sana Özel Miks", "title_en": "Made For You", "visible": True},
            {"id": "morning_energy", "title_tr": "Sabah Enerjisi", "title_en": "Morning Energy", "visible": True},
            {"id": "night_drive", "title_tr": "Gece Sürüşü", "title_en": "Night Drive", "visible": True},
            {"id": "forgotten", "title_tr": "Unuttukların", "title_en": "Forgotten Gems", "visible": True},
            {"id": "continue", "title_tr": "Devam Et", "title_en": "Continue Listening", "visible": True},
            {"id": "recent_added", "title_tr": "Son Eklenenler", "title_en": "Recently Added", "visible": True},
            {"id": "most_played", "title_tr": "En Çok Dinlenenler", "title_en": "Most Played", "visible": True},
        ]

    def get_home_layout_config(self) -> List[Dict[str, Any]]:
        import json
        defaults = self.default_home_layout()
        raw = self.get_setting("home_layout_json", "")
        if not raw:
            return defaults
        try:
            saved = json.loads(raw)
            if not isinstance(saved, list):
                return defaults
            by_id = {str(it.get("id")): it for it in saved if isinstance(it, dict) and it.get("id")}
            merged = []
            for d in defaults:
                ov = by_id.get(d["id"])
                if ov:
                    merged.append({
                        "id": d["id"],
                        "title_tr": str(ov.get("title_tr") or d["title_tr"]).strip() or d["title_tr"],
                        "title_en": str(ov.get("title_en") or d["title_en"]).strip() or d["title_en"],
                        "visible": bool(ov.get("visible", True)),
                    })
                else:
                    merged.append(dict(d))
            return merged
        except Exception:
            return defaults

    def save_home_layout_config(self, config: List[Dict[str, Any]]):
        import json
        self.set_setting("home_layout_json", json.dumps(config, ensure_ascii=False))

    # ---------------------------------------------------------
    # BackupRepository (JSON Yedekleme & Geri Yükleme)
    # ---------------------------------------------------------
    def export_json_backup(self, dest_json_path: str) -> bool:
        import json
        try:
            with self._get_connection() as conn:
                songs = [dict(r) for r in conn.execute("SELECT * FROM songs ORDER BY id ASC;").fetchall()]
                playlists = [dict(r) for r in conn.execute("SELECT * FROM playlists ORDER BY id ASC;").fetchall()]
                pl_songs = [dict(r) for r in conn.execute("SELECT * FROM playlist_songs ORDER BY playlist_id, order_idx;").fetchall()]
                settings = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM settings;").fetchall()}
                trims = [dict(r) for r in conn.execute("SELECT * FROM track_trims;").fetchall()]
            payload = {
                "version": 1,
                "songs": songs,
                "playlists": playlists,
                "playlist_songs": pl_songs,
                "settings": settings,
                "track_trims": trims,
            }
            Path(dest_json_path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            return True
        except Exception:
            return False

    def import_json_backup(self, src_json_path: str) -> Dict[str, int]:
        import json
        stats = {"songs_updated": 0, "playlists_restored": 0, "settings_restored": 0}
        raw = Path(src_json_path).read_text(encoding="utf-8-sig")
        data = json.loads(raw)
        if not isinstance(data, dict):
            return stats

        with self._get_connection() as conn:
            cur = conn.cursor()
            old_to_new_song: Dict[int, int] = {}
            for s in data.get("songs") or []:
                fp = s.get("file_path") or ""
                row = cur.execute("SELECT id FROM songs WHERE file_path = ?;", (fp,)).fetchone()
                if row:
                    nid = int(row["id"])
                    old_to_new_song[int(s["id"])] = nid
                    cur.execute(
                        "UPDATE songs SET favorite = ?, play_count = MAX(play_count, ?), rating = ? WHERE id = ?;",
                        (int(s.get("favorite") or 0), int(s.get("play_count") or 0), int(s.get("rating") or 0), nid)
                    )
                    stats["songs_updated"] += 1

            old_to_new_pl: Dict[int, int] = {}
            for pl in data.get("playlists") or []:
                pname = (pl.get("name") or "").strip()
                if not pname:
                    continue
                cur.execute(
                    "INSERT OR IGNORE INTO playlists (name, description, cover_path, pinned) VALUES (?, ?, ?, ?);",
                    (pname, pl.get("description", ""), pl.get("cover_path", ""), int(pl.get("pinned") or 0))
                )
                row = cur.execute("SELECT id FROM playlists WHERE name = ?;", (pname,)).fetchone()
                if row:
                    old_to_new_pl[int(pl["id"])] = int(row["id"])
                    stats["playlists_restored"] += 1

            for ps in data.get("playlist_songs") or []:
                npl = old_to_new_pl.get(int(ps.get("playlist_id") or 0))
                nsid = old_to_new_song.get(int(ps.get("song_id") or 0))
                if npl and nsid:
                    cur.execute(
                        "INSERT OR IGNORE INTO playlist_songs (playlist_id, song_id, order_idx) VALUES (?, ?, ?);",
                        (npl, nsid, int(ps.get("order_idx") or 0))
                    )

            for k, v in (data.get("settings") or {}).items():
                cur.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?);", (str(k), str(v)))
                stats["settings_restored"] += 1

            for tr in data.get("track_trims") or []:
                nsid = old_to_new_song.get(int(tr.get("song_id") or 0))
                if nsid:
                    cur.execute(
                        "INSERT OR REPLACE INTO track_trims (song_id, start_ms, end_ms) VALUES (?, ?, ?);",
                        (nsid, int(tr.get("start_ms") or 0), int(tr.get("end_ms") or 0))
                    )
            conn.commit()
        return stats
