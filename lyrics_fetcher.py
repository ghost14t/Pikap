"""
Pikap - Otomatik Şarkı Sözü İndirici (Lyrics Fetcher)
LRCLIB açık veri tabanından senkronize (.lrc) zaman damgalı sözleri bulur,
süre (±3 sn) ve başlık/sanatçı benzerliğiyle doğrular, bulunamayanlar için
30 günlük negatif önbellek (.lrc.none) tutar.
"""

import re
import time
import json
import difflib
import logging
import urllib.request
import urllib.parse
from pathlib import Path
from typing import Optional, List
from PySide6.QtCore import QThread, Signal

logger = logging.getLogger("pikap")

_TRAILING_SUFFIX_RE = re.compile(
    r"\s*[\(\[\{]\s*(?:official[^)\]\}]*|lyric[^)\]\}]*|live[^)\]\}]*|remaster[^)\]\}]*|"
    r"remix[^)\]\}]*|feat\.?[^)\]\}]*|ft\.?[^)\]\}]*|audio|video|hd|hq|\d{4}\s*remaster[^)\]\}]*)\s*[\)\]\}]\s*$",
    re.IGNORECASE,
)


def _clean_lyric_title(title: str) -> str:
    """Başlığın başındaki parantezleri ('(Don't Fear) The Reaper') korur, yalnızca sondaki ekleri siler."""
    t = (title or "").strip()
    while True:
        nt = _TRAILING_SUFFIX_RE.sub("", t).strip()
        if nt == t or not nt:
            break
        t = nt
    return t or (title or "").strip()


def _artist_variants(artist: str) -> List[str]:
    """'Simon & Garfunkel' gibi ikili/grup isimlerini önce tam haliyle, başarısızsa ilk sanatçıyla dener."""
    a = (artist or "").strip()
    if not a:
        return [""]
    variants = [a]
    primary = re.split(r"\s*(?:,|feat\.?|ft\.?|;)\s*", a, flags=re.IGNORECASE)[0].strip()
    if primary and primary not in variants:
        variants.append(primary)
    return variants


def fetch_lrclib_synced(title: str, artist: str, duration_sec: int = 0) -> Optional[str]:
    """LRCLIB /api/get ile tam eşleşme arar (senkronize tercih edilir)."""
    clean_t = _clean_lyric_title(title)
    if not clean_t:
        return None

    for art_try in _artist_variants(artist):
        try:
            params: dict = {"track_name": clean_t, "artist_name": art_try}
            if duration_sec > 0:
                params["duration"] = str(duration_sec)
            url = f"https://lrclib.net/api/get?{urllib.parse.urlencode(params)}"
            req = urllib.request.Request(url, headers={"User-Agent": "PikapMusicPlayer/2.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                synced = data.get("syncedLyrics")
                plain = data.get("plainLyrics")
                if synced or plain:
                    return synced or plain
        except urllib.error.HTTPError as he:
            if he.code != 404:
                logger.debug("LRCLIB /api/get HTTP %s (%s - %s)", he.code, clean_t, art_try)
        except Exception as e:
            logger.debug("LRCLIB /api/get error (%s - %s): %s", clean_t, art_try, e)
    return None


def fetch_lrclib_search(title: str, artist: str, duration_sec: int = 0) -> Optional[str]:
    """LRCLIB /api/search ile arama yapar; süre ±3 sn ve benzerlik skoruna göre en iyi eşleşmeyi seçer."""
    clean_t = _clean_lyric_title(title)
    if not clean_t:
        return None

    try:
        q = f"{clean_t} {artist}".strip()
        url = f"https://lrclib.net/api/search?{urllib.parse.urlencode({'q': q})}"
        req = urllib.request.Request(url, headers={"User-Agent": "PikapMusicPlayer/2.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            results = json.loads(resp.read().decode("utf-8"))
            if not isinstance(results, list) or not results:
                return None

            best_lyrics = None
            best_score = -1.0
            wt = clean_t.lower()
            wa = (artist or "").lower()

            for item in results:
                if item.get("instrumental"):
                    continue
                synced = item.get("syncedLyrics")
                plain = item.get("plainLyrics")
                if not (synced or plain):
                    continue

                gt = str(item.get("trackName") or "").lower()
                ga = str(item.get("artistName") or "").lower()
                t_sim = difflib.SequenceMatcher(None, wt, gt).ratio()
                a_sim = difflib.SequenceMatcher(None, wa, ga).ratio() if wa else 0.7
                if t_sim < 0.48:
                    continue

                score = (t_sim * 2.0) + (a_sim * 1.2) + (0.6 if synced else 0.0)
                item_dur = int(float(item.get("duration") or 0))
                if duration_sec > 0 and item_dur > 0:
                    diff = abs(item_dur - duration_sec)
                    if diff <= 3:
                        score += 1.5
                    elif diff <= 8:
                        score += 0.5
                    elif diff > 25:
                        score -= 1.2

                if score > best_score:
                    best_score = score
                    best_lyrics = synced or plain

            return best_lyrics
    except Exception as e:
        logger.debug("LRCLIB /api/search error (%s - %s): %s", clean_t, artist, e)
    return None


def fetch_online_lyrics(title: str, artist: str, duration_sec: int = 0) -> Optional[str]:
    result = fetch_lrclib_synced(title, artist, duration_sec)
    if result:
        return result
    return fetch_lrclib_search(title, artist, duration_sec)


class AutoLyricsWorker(QThread):
    """Arka planda söz arayıp .lrc olarak diske kaydeden iş parçacığı (30 günlük .lrc.none negatif önbellekli)."""

    lyrics_found = Signal(str)
    lyrics_failed = Signal()

    def __init__(self, file_path: str, title: str, artist: str,
                 duration_ms: int = 0, online_enabled: bool = True, parent=None):
        super().__init__(parent)
        self.file_path = file_path
        self.title = title
        self.artist = artist
        self.duration_sec = max(0, int(duration_ms or 0) // 1000)
        self.online_enabled = online_enabled

    def run(self):
        if not self.file_path:
            self.lyrics_failed.emit()
            return

        p = Path(self.file_path)
        lrc_path = p.with_suffix(".lrc")
        if lrc_path.exists() and lrc_path.stat().st_size > 15:
            self.lyrics_found.emit(str(lrc_path))
            return

        if not self.online_enabled:
            self.lyrics_failed.emit()
            return

        none_marker = Path(str(lrc_path) + ".none")
        if none_marker.exists():
            try:
                if (time.time() - none_marker.stat().st_mtime) < (30 * 86400):
                    self.lyrics_failed.emit()
                    return
            except Exception:
                pass

        lyrics_content = fetch_online_lyrics(self.title, self.artist, self.duration_sec)
        if lyrics_content:
            try:
                with open(lrc_path, "w", encoding="utf-8") as f:
                    f.write(lyrics_content)
                if none_marker.exists():
                    try:
                        none_marker.unlink()
                    except Exception:
                        pass
                self.lyrics_found.emit(str(lrc_path))
                return
            except Exception as e:
                logger.warning("Failed writing LRC file %s: %s", lrc_path, e)
        else:
            try:
                none_marker.write_text("none", encoding="utf-8")
            except Exception:
                pass

        self.lyrics_failed.emit()
