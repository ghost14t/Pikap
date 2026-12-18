"""
Pikap - 4-Motorlu Şarkı Tanıma Motoru ("Bu Şarkı Ne?") & Canlı Mikrofon Ses Dalgası
Paralel olarak 4 bağımsız kaynaktan söz/nakarat/melodi ipucu arar:
  1. Genius Lyric API (editöryal / liste / çeviri gürültü filtresi ile)
  2. YouTube Lyrics Arama
  3. LRCLIB Açık Söz Veritabanı
  4. iTunes Search API (30 sn AAC ön dinleme URL'si ile)
Ayrıca QAudioSource üzerinden canlı mikrofon ses dalgası yakalar.
"""

import re
import json
import math
import logging
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any, Optional

import numpy as np
from PySide6.QtCore import QObject, Signal, QThread, QIODevice
from PySide6.QtMultimedia import QMediaDevices, QAudioFormat

from downloader import secure_http_get, search_youtube, DownloadDeduplicator

logger = logging.getLogger("pikap")

try:
    from PySide6.QtMultimedia import QAudioSource
    _HAS_AUDIO_SOURCE = True
except Exception:
    QAudioSource = None
    _HAS_AUDIO_SOURCE = False


# Genius editöryal / liste / çeviri / romanizasyon gürültü filtresi
_GENIUS_EDITORIAL_NOISE_RE = re.compile(
    r"(?:\bgenius\b|tracklist|album\s*credits|liner\s*notes|best\s*songs\s*of|"
    r"top\s*\d+\s*songs|playlist|release\s*calendar|romanization|romanized|"
    r"tradu[cç][aã]o|traduction|übersetzung|[çc]eviri|translation\b|annotated)",
    re.IGNORECASE,
)


def is_genius_editorial_noise(title: str, artist: str) -> bool:
    """Genius arama sonuçlarındaki liste/çeviri/editöryal sayfalarını eler."""
    t = (title or "").strip()
    a = (artist or "").strip()
    if not t or not a:
        return True
    if _GENIUS_EDITORIAL_NOISE_RE.search(t) or _GENIUS_EDITORIAL_NOISE_RE.search(a):
        return True
    if a.lower().startswith("genius "):
        return True
    return False


def _search_engine_genius(snippet: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    try:
        url = f"https://genius.com/api/search/multi?per_page=5&q={urllib.parse.quote(snippet)}"
        raw = secure_http_get(url, timeout=5.5)
        data = json.loads(raw.decode("utf-8"))
        sections = data.get("response", {}).get("sections", []) or []
        for sec in sections:
            if sec.get("type") not in ("lyric", "song", "top_hit"):
                continue
            for hit in sec.get("hits", []) or []:
                if hit.get("type") not in ("song", "lyric"):
                    continue
                res = hit.get("result") or {}
                title = (res.get("title") or "").strip()
                artist = ((res.get("primary_artist") or {}).get("name") or res.get("artist_names") or "").strip()
                if is_genius_editorial_noise(title, artist):
                    continue
                thumb = res.get("song_art_image_thumbnail_url") or res.get("header_image_thumbnail_url") or ""
                out.append({
                    "title": title,
                    "artist": artist,
                    "thumbnail": thumb,
                    "duration": 0,
                    "engine": "Genius",
                    "weight": 1.35 if sec.get("type") == "lyric" else 1.15,
                })
    except Exception as e:
        logger.debug("Genius recognition engine error: %s", e)
    return out


def _search_engine_lrclib(snippet: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    try:
        url = f"https://lrclib.net/api/search?q={urllib.parse.quote(snippet)}"
        raw = secure_http_get(url, timeout=5.5)
        items = json.loads(raw.decode("utf-8"))
        if isinstance(items, list):
            for it in items[:6]:
                title = (it.get("trackName") or "").strip()
                artist = (it.get("artistName") or "").strip()
                if not title:
                    continue
                out.append({
                    "title": title,
                    "artist": artist or "Bilinmeyen Sanatçı",
                    "album": (it.get("albumName") or "").strip(),
                    "duration": int(float(it.get("duration") or 0)),
                    "thumbnail": "",
                    "engine": "LRCLIB",
                    "weight": 1.25,
                })
    except Exception as e:
        logger.debug("LRCLIB recognition engine error: %s", e)
    return out


def _search_engine_itunes(snippet: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    try:
        url = f"https://itunes.apple.com/search?term={urllib.parse.quote(snippet)}&entity=song&limit=6"
        raw = secure_http_get(url, timeout=5.5)
        data = json.loads(raw.decode("utf-8"))
        for it in (data.get("results") or [])[:6]:
            title = (it.get("trackName") or "").strip()
            artist = (it.get("artistName") or "").strip()
            if not title:
                continue
            art = (it.get("artworkUrl100") or "").replace("100x100bb", "600x600bb")
            out.append({
                "title": title,
                "artist": artist or "Bilinmeyen Sanatçı",
                "album": (it.get("collectionName") or "").strip(),
                "duration": int((it.get("trackTimeMillis") or 0) // 1000),
                "thumbnail": art,
                "preview_url": it.get("previewUrl") or "",
                "engine": "iTunes",
                "weight": 1.10,
            })
    except Exception as e:
        logger.debug("iTunes recognition engine error: %s", e)
    return out


def _search_engine_youtube_lyrics(snippet: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    try:
        q = f"{snippet} lyrics"
        yt_items = search_youtube(q, max_results=4)
        for it in yt_items:
            out.append({
                "id": it.get("id"),
                "title": it.get("title") or "",
                "artist": it.get("artist") or "",
                "duration": int(it.get("duration") or 0),
                "thumbnail": it.get("thumbnail") or "",
                "url": it.get("url") or "",
                "engine": "YouTube",
                "weight": 1.15,
            })
    except Exception as e:
        logger.debug("YouTube lyrics recognition engine error: %s", e)
    return out


def recognize_song_4_engines(lyric_or_hint: str) -> List[Dict[str, Any]]:
    """
    4 motoru (Genius, YouTube Lyrics, LRCLIB, iTunes) paralel çalıştırır,
    sonuçları DownloadDeduplicator imzasıyla birleştirip güven puanına göre sıralar.
    """
    q = (lyric_or_hint or "").strip()
    if len(q) < 2:
        return []

    engines = [
        _search_engine_genius,
        _search_engine_youtube_lyrics,
        _search_engine_lrclib,
        _search_engine_itunes,
    ]

    raw_hits: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(fn, q) for fn in engines]
        for fut in as_completed(futures, timeout=10.0):
            try:
                res = fut.result()
                if res:
                    raw_hits.extend(res)
            except Exception:
                continue

    merged: Dict[str, Dict[str, Any]] = {}
    for idx, hit in enumerate(raw_hits):
        title = (hit.get("title") or "").strip()
        artist = (hit.get("artist") or "").strip()
        sig = DownloadDeduplicator.compute_signature(title, artist)
        if not sig or sig == "::":
            continue

        if sig not in merged:
            merged[sig] = {
                "id": hit.get("id") or f"rec_{abs(hash(sig)) % 10000000}",
                "title": title,
                "artist": artist or "Bilinmeyen Sanatçı",
                "album": hit.get("album") or "Keşfet",
                "duration": int(hit.get("duration") or 0),
                "thumbnail": hit.get("thumbnail") or "",
                "url": hit.get("url") or "",
                "preview_url": hit.get("preview_url") or "",
                "query": f"{artist} - {title}".strip(" -"),
                "is_spotify": not bool(hit.get("url")),
                "engines": [hit["engine"]],
                "score": float(hit.get("weight", 1.0)) - (idx * 0.02),
            }
        else:
            m = merged[sig]
            eng = hit["engine"]
            if eng not in m["engines"]:
                m["engines"].append(eng)
                m["score"] += float(hit.get("weight", 1.0)) + 0.45  # Çoklu motor onay bonusu
            if not m["thumbnail"] and hit.get("thumbnail"):
                m["thumbnail"] = hit["thumbnail"]
            if not m["url"] and hit.get("url"):
                m["url"] = hit["url"]
                m["is_spotify"] = False
            if not m["preview_url"] and hit.get("preview_url"):
                m["preview_url"] = hit["preview_url"]
            if not m["duration"] and hit.get("duration"):
                m["duration"] = int(hit["duration"])

    ranked = sorted(merged.values(), key=lambda x: x["score"], reverse=True)
    for item in ranked:
        item["engine_badge"] = " · ".join(item["engines"])
    return ranked[:12]


class SongRecognitionWorker(QThread):
    """4-motorlu şarkı tanıma işlemini arka planda yürüten iş parçacığı."""

    results_ready = Signal(list)
    failed = Signal(str)

    def __init__(self, query_text: str, parent=None):
        super().__init__(parent)
        self.query_text = query_text

    def run(self):
        try:
            matches = recognize_song_4_engines(self.query_text)
            self.results_ready.emit(matches)
        except Exception as e:
            self.failed.emit(str(e))


class _MicLevelIODevice(QIODevice):
    """Mikrofon PCM akışından canlı 20-bant ses dalgası genliği hesaplayan hafif QIODevice."""

    levels_ready = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._buf = bytearray()

    def open_write(self):
        self.open(QIODevice.OpenModeFlag.WriteOnly)

    def readData(self, maxlen: int) -> bytes:
        return b""

    def writeData(self, data: bytes) -> int:
        raw = bytes(data)
        if not raw:
            return 0
        self._buf.extend(raw)
        if len(self._buf) >= 2048:
            chunk = bytes(self._buf[-2048:])
            del self._buf[:-1024]
            try:
                samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) / 32768.0
                if samples.size >= 160:
                    n_bars = 20
                    step = samples.size // n_bars
                    bars = []
                    for i in range(n_bars):
                        seg = samples[i * step:(i + 1) * step]
                        rms = float(np.sqrt(np.mean(seg * seg)))
                        val = min(1.0, max(0.06, math.sqrt(rms * 8.5)))
                        bars.append(val)
                    self.levels_ready.emit(bars)
            except Exception:
                pass
        return len(raw)


class MicrophoneWaveMonitor(QObject):
    """QAudioSource tabanlı canlı mikrofon dinleme ve ses dalgası üreteci."""

    levels_updated = Signal(list)
    status_changed = Signal(bool, str)  # (is_listening, message)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._audio_src = None
        self._io_dev: Optional[_MicLevelIODevice] = None
        self._listening: bool = False

    def is_listening(self) -> bool:
        return self._listening

    def start_listening(self) -> bool:
        if self._listening:
            return True
        if not _HAS_AUDIO_SOURCE:
            self.status_changed.emit(False, "Ses girişi modülü kullanılamıyor.")
            return False

        try:
            dev = QMediaDevices.defaultAudioInput()
            if dev.isNull():
                self.status_changed.emit(False, "Mikrofon bulunamadı — duyduğunuz nakaratı yazarak arayabilirsiniz.")
                return False

            fmt = QAudioFormat()
            fmt.setSampleRate(16000)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            if not dev.isFormatSupported(fmt):
                fmt = dev.preferredFormat()

            self._io_dev = _MicLevelIODevice(self)
            self._io_dev.levels_ready.connect(self.levels_updated.emit)
            self._io_dev.open_write()

            self._audio_src = QAudioSource(dev, fmt, self)
            self._audio_src.start(self._io_dev)
            self._listening = True
            self.status_changed.emit(True, f"Dinleniyor ({dev.description()})… Duyduğunuz sözleri aşağıya da girebilirsiniz.")
            return True
        except Exception as e:
            self._listening = False
            self.status_changed.emit(False, f"Mikrofon açılamadı: {e}")
            return False

    def stop_listening(self):
        if self._audio_src is not None:
            try:
                self._audio_src.stop()
            except Exception:
                pass
            self._audio_src = None
        if self._io_dev is not None:
            try:
                self._io_dev.close()
            except Exception:
                pass
            self._io_dev = None
        if self._listening:
            self._listening = False
            self.status_changed.emit(False, "Mikrofon dinlemesi durduruldu.")
