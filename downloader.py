"""
Pikap - Güvenli & Akıllı Çevrim İçi Müzik Çözümleme ve İndirme Motoru
- DownloadDeduplicator: Spotify, YouTube, VEVO, - Topic, Netd Müzik, MüzikTürk ve Türkçe karakter tekilleştirme
- Sertifika doğrulamalı TLS (ssl.create_default_context) + İsteğe bağlı DNS-over-HTTPS (Cloudflare 1.1.1.1 / Google 8.8.8.8)
- Tam Spotify URI (spotify:track/album/playlist:ID) & bölgesel link (intl-tr, intl-pt-BR vb.) ve tr.get("uri") gerçek ID desteği
- Semaphore(2) eşzamanlılık sınırlı, anlık kesin iptal, yarım dosya temizliği, Range-chunk devam & 3x üstel tekrar denemeli kuyruk
- İndirme bitiminde otomatik arka plan senkron .lrc indirme ve iTunes 30 sn AAC ön dinleme yedeği.
"""

import os
import re
import ssl
import time
import json
import uuid
import socket
import http.client
import logging
import threading
import urllib.request
import urllib.parse
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple, Set

from PySide6.QtCore import QObject, Signal, QThread

from tagger import clean_title_string, parse_filename_fallback

logger = logging.getLogger("pikap")

try:
    import imageio_ffmpeg
    FFMPEG_PATH = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    FFMPEG_PATH = None

# İsteğe bağlı DNS-over-HTTPS küresel durumu ("off" | "cloudflare" | "google")
_DOH_PROVIDER: str = "off"
_DOH_CACHE: Dict[str, Tuple[str, float]] = {}
_DOH_LOCK = threading.Lock()


def set_doh_provider(provider: str):
    """DNS-over-HTTPS sağlayıcısını ayarlar: 'off', 'cloudflare' (1.1.1.1) veya 'google' (8.8.8.8)."""
    global _DOH_PROVIDER
    p = (provider or "off").strip().lower()
    _DOH_PROVIDER = p if p in ("off", "cloudflare", "google") else "off"


def get_doh_provider() -> str:
    return _DOH_PROVIDER


def get_verified_ssl_context() -> ssl.SSLContext:
    """Tam sertifika doğrulamalı TLS bağlamı üretir."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def resolve_host_doh(hostname: str, provider: str = "cloudflare", timeout: float = 3.5) -> Optional[str]:
    """Cloudflare (1.1.1.1) veya Google (8.8.8.8) DNS-over-HTTPS JSON uç noktasından A kaydı çözer."""
    if not hostname or re.match(r"^\d+\.\d+\.\d+\.\d+$", hostname):
        return hostname

    now = time.time()
    cache_key = f"{provider}:{hostname}"
    with _DOH_LOCK:
        cached = _DOH_CACHE.get(cache_key)
        if cached and cached[1] > now:
            return cached[0]

    ctx = get_verified_ssl_context()
    endpoints = (
        [f"https://1.1.1.1/dns-query?name={urllib.parse.quote(hostname)}&type=A",
         f"https://8.8.8.8/resolve?name={urllib.parse.quote(hostname)}&type=A"]
        if provider != "google"
        else [f"https://8.8.8.8/resolve?name={urllib.parse.quote(hostname)}&type=A",
              f"https://1.1.1.1/dns-query?name={urllib.parse.quote(hostname)}&type=A"]
    )

    for ep in endpoints:
        try:
            req = urllib.request.Request(
                ep,
                headers={"Accept": "application/dns-json", "User-Agent": "PikapMusicPlayer/2.5"}
            )
            with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                for ans in payload.get("Answer", []) or []:
                    if int(ans.get("type", 0)) == 1 and ans.get("data"):
                        ip = str(ans["data"]).strip()
                        ttl = max(60, min(3600, int(ans.get("TTL", 300))))
                        with _DOH_LOCK:
                            _DOH_CACHE[cache_key] = (ip, now + ttl)
                        return ip
        except Exception as e:
            logger.debug("DoH lookup failed via %s for %s: %s", ep, hostname, e)
    return None


def secure_http_get(url: str, headers: Optional[Dict[str, str]] = None,
                    timeout: float = 8.0, use_doh: Optional[bool] = None) -> bytes:
    """
    Tam sertifika ve SNI doğrulamalı HTTPS GET.
    DoH aktifse hedef IP'ye doğrudan bağlanıp TLS SNI'da orijinal hostname doğrulaması yapar.
    Zararlı şemaları (javascript:, file:, data: vb.) kesin olarak reddeder.
    """
    parsed = urllib.parse.urlparse((url or "").strip())
    if parsed.scheme not in ("https", "http"):
        raise ValueError(f"Desteklenmeyen veya güvensiz URI şeması: {parsed.scheme}")
    if not parsed.hostname:
        raise ValueError("Geçersiz URL hostname")

    hdrs = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Pikap/2.5"}
    if headers:
        hdrs.update(headers)

    ctx = get_verified_ssl_context()
    doh_active = (_DOH_PROVIDER != "off") if use_doh is None else bool(use_doh)

    if doh_active and parsed.scheme == "https":
        prov = _DOH_PROVIDER if _DOH_PROVIDER != "off" else "cloudflare"
        ip = resolve_host_doh(parsed.hostname, provider=prov, timeout=min(3.5, timeout))
        if ip and ip != parsed.hostname:
            port = parsed.port or 443
            path_q = parsed.path or "/"
            if parsed.query:
                path_q += f"?{parsed.query}"
            raw_sock = None
            tls_sock = None
            try:
                raw_sock = socket.create_connection((ip, port), timeout=timeout)
                tls_sock = ctx.wrap_socket(raw_sock, server_hostname=parsed.hostname)
                conn = http.client.HTTPSConnection(parsed.hostname, port=port, context=ctx, timeout=timeout)
                conn.sock = tls_sock
                req_hdrs = dict(hdrs)
                req_hdrs["Host"] = parsed.hostname
                conn.request("GET", path_q, headers=req_hdrs)
                resp = conn.getresponse()
                if resp.status in (301, 302, 303, 307, 308):
                    loc = resp.getheader("Location")
                    conn.close()
                    if loc:
                        next_url = urllib.parse.urljoin(url, loc)
                        return secure_http_get(next_url, headers=headers, timeout=timeout, use_doh=use_doh)
                if 200 <= resp.status < 300:
                    body = resp.read()
                    conn.close()
                    return body
                conn.close()
            except Exception as e:
                logger.debug("DoH direct TLS connection fallback for %s: %s", parsed.hostname, e)
                for s_obj in (tls_sock, raw_sock):
                    if s_obj is not None:
                        try:
                            s_obj.close()
                        except Exception:
                            pass

    req = urllib.request.Request(url, headers=hdrs)
    if parsed.scheme == "https":
        with urllib.request.urlopen(req, context=ctx, timeout=timeout) as r:
            return r.read()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# =============================================================================
# 1. TEKİL ŞARKI İNDİRME TEKİLLEŞTİRİCİ (DownloadDeduplicator)
# =============================================================================

class DownloadDeduplicator:
    """
    Spotify, YouTube, VEVO, '- Topic', Netd Müzik, MüzikTürk ve farklı re-upload kanallarındaki
    aynı şarkıyı tek bir kanonik imzada ('sanatci::baslik') birleştirir.
    """

    _CHANNEL_NOISE_RE = re.compile(
        r"\b(?:"
        r"netd\s*m[üu]zik|m[üu]zikt[üu]rk|poll\s*production|dmc|dokuz\s*sekiz\s*m[üu]zik|"
        r"avrupa\s*m[üu]zik|sony\s*music|universal\s*music|warner\s*music|spinnin\s*records|"
        r"official\s*artist\s*channel|official\s*channel|resmi\s*kanal|"
        r"bilinmeyen\s*sanat[çc][ıi]|unknown\s*artist|various\s*artists|[çc]e[şs]itli\s*sanat[çc][ıi]lar"
        r")\b",
        re.IGNORECASE,
    )

    _ARTIST_SUFFIX_RE = re.compile(
        r"(?:\s*-\s*topic\b|\s*vevo\b|\s*official\b|\s*tv\b|\s*music\b)$",
        re.IGNORECASE,
    )

    _BRACKET_NOISE_RE = re.compile(
        r"[\(\[\{][^\)\]\}]*?\b(?:"
        r"official|resmi|video|audio|klip|clip|lyric|lyrics|s[öo]zleri|karaoke|visualizer|"
        r"hd|hq|4k|8k|1080p|720p|320\s*kbps|flac|remaster(?:ed)?|live|canl[ıi]|"
        r"feat\.?|ft\.?|prod\.?|netd|m[üu]zikt[üu]rk|vevo|topic|mp3\.pm|youtube"
        r")\b[^\)\]\}]*?[\)\]\}]",
        re.IGNORECASE,
    )

    _TRAILING_TAG_RE = re.compile(
        r"(?:\s*(?:[-|•·]\s*)?(?:official\s*(?:music\s*)?(?:video|audio|lyric\s*video)|"
        r"resmi\s*(?:video\s*)?klip|lyric\s*video|lyrics|s[öo]zleri|hd|4k|8k|hq|1080p|720p|remastered(?:\s*\d{4})?))+$",
        re.IGNORECASE,
    )

    _FEAT_INLINE_RE = re.compile(r"\s+(?:feat\.?|ft\.?)\s+.+$", re.IGNORECASE)

    # DB önbelleği (2.000+ tekilleştirme sorgusunda <10 ms performans için)
    _cache_lock = threading.Lock()
    _cached_db_key: Tuple[str, int, int] = ("", -1, -1)
    _cached_full_sigs: Set[str] = set()
    _cached_title_to_artists: Dict[str, Set[str]] = {}

    @staticmethod
    def tr_fold(text: str) -> str:
        """Türkçe karakterleri koruyarak küçük harfe indirger ve aynı harfleri tekilleştirir."""
        if not text:
            return ""
        s = (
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
        # Aksanlı Latin varyantlarını sadeleştirirken Türkçe harfleri koru
        s = (
            s.replace("â", "a")
            .replace("î", "i")
            .replace("û", "u")
        )
        return s

    @classmethod
    def _clean_artist_raw(cls, artist: str) -> str:
        if not artist:
            return ""
        a = str(artist).replace("_", " ").strip()
        # VEVO birleşik kanal isimleri: "TarkanVEVO" -> "Tarkan", "AdeleVEVO" -> "Adele"
        if len(a) > 4 and a.lower().endswith("vevo") and " " not in a:
            a = a[:-4]
        a = cls._ARTIST_SUFFIX_RE.sub("", a).strip()
        if cls._CHANNEL_NOISE_RE.fullmatch(a) or cls._CHANNEL_NOISE_RE.search(a):
            # Tamamen kanal adıysa ("Netd Müzik", "MüzikTürk") sanatçı sayma
            cleaned_ch = cls._CHANNEL_NOISE_RE.sub("", a).strip(" -_|•·")
            if len(cleaned_ch) < 2:
                return ""
            a = cleaned_ch
        a = cls._FEAT_INLINE_RE.sub("", a)
        # Çoklu sanatçı ayraçlarında birincil sanatçıyı al ("Tarkan, Sezen Aksu" -> "Tarkan")
        primary = re.split(r"\s*(?:,|;|/|×|\bx\b)\s*", a, maxsplit=1)[0].strip()
        return primary or a

    @classmethod
    def _alnum_compact(cls, text: str) -> str:
        folded = cls.tr_fold(text)
        # Türkçe ı<->i ve ş<->s gibi klavye farklarında dahi aynı şarkıyı yakalamak için ASCII-safe katlama
        ascii_tr = (
            folded.replace("ı", "i")
            .replace("ş", "s")
            .replace("ğ", "g")
            .replace("ü", "u")
            .replace("ö", "o")
            .replace("ç", "c")
        )
        return re.sub(r"[^a-z0-9]+", "", ascii_tr)

    @classmethod
    def extract_canonical_parts(cls, title: str, artist: str = "") -> Tuple[str, str]:
        """(norm_artist, norm_title) çiftini kanal/video gürültüsünden arındırarak döndürür."""
        raw_t = str(title or "").replace("_", " ").strip()
        raw_a = cls._clean_artist_raw(artist)

        # Parantez içi video/kanal gürültülerini ve sondaki "- Official Video" eklerini temizle
        t = cls._BRACKET_NOISE_RE.sub(" ", raw_t)
        t = cls._TRAILING_TAG_RE.sub("", t)
        t = re.sub(r"[\(\[\{]\s*[\)\]\}]", " ", t)
        t = re.sub(r"\s+", " ", t).strip(" -|•·")

        # Başlık içinde "Sanatçı - Şarkı" gömülüyse ayrıştır (özellikle Netd Müzik / YouTube yüklemeleri)
        spaced_sep = re.compile(r"\s+[-–—]\s+")
        if spaced_sep.search(t):
            left, right = spaced_sep.split(t, maxsplit=1)
            left_clean = cls._clean_artist_raw(left)
            right_clean = cls._TRAILING_TAG_RE.sub("", right).strip()
            if left_clean and right_clean:
                if not raw_a or cls._alnum_compact(left_clean) == cls._alnum_compact(raw_a):
                    raw_a = left_clean
                    t = right_clean
                elif cls._alnum_compact(right_clean) == cls._alnum_compact(raw_a):
                    # Bazı kanallar "Şarkı - Sanatçı" yazar
                    t = left.strip()

        t = cls._FEAT_INLINE_RE.sub("", t)
        t = cls._BRACKET_NOISE_RE.sub(" ", t)

        norm_a = cls._alnum_compact(raw_a)
        norm_t = cls._alnum_compact(t)

        # Başlığın sonunda/başında sanatçı adı tekrar ediyorsa çıkar ("You Rock My World Michael Jackson")
        if norm_a and len(norm_a) >= 3 and norm_t != norm_a:
            if norm_t.startswith(norm_a) and len(norm_t) > len(norm_a) + 2:
                norm_t = norm_t[len(norm_a):]
            elif norm_t.endswith(norm_a) and len(norm_t) > len(norm_a) + 2:
                norm_t = norm_t[:-len(norm_a)]

        return norm_a, norm_t

    @classmethod
    def compute_signature(cls, title: str, artist: str = "") -> str:
        norm_a, norm_t = cls.extract_canonical_parts(title, artist)
        if not norm_t:
            return ""
        return f"{norm_a}::{norm_t}" if norm_a else f"::{norm_t}"

    @classmethod
    def invalidate_cache(cls):
        with cls._cache_lock:
            cls._cached_db_key = ("", -1, -1)
            cls._cached_full_sigs.clear()
            cls._cached_title_to_artists.clear()

    @classmethod
    def _ensure_library_index(cls, db) -> Tuple[Set[str], Dict[str, Set[str]]]:
        db_path_str = str(getattr(db, "db_path", id(db)))
        with db._get_connection() as conn:
            row = conn.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM songs;").fetchone()
            cnt, max_id = int(row[0] or 0), int(row[1] or 0)
            key = (db_path_str, cnt, max_id)
            with cls._cache_lock:
                if key == cls._cached_db_key:
                    return set(cls._cached_full_sigs), dict(cls._cached_title_to_artists)

            rows = conn.execute("SELECT title, artist FROM songs;").fetchall()

        full_sigs: Set[str] = set()
        t_map: Dict[str, Set[str]] = {}
        for r in rows:
            na, nt = cls.extract_canonical_parts(r["title"] or "", r["artist"] or "")
            if not nt:
                continue
            full_sigs.add(f"{na}::{nt}")
            t_map.setdefault(nt, set()).add(na)

        with cls._cache_lock:
            cls._cached_db_key = key
            cls._cached_full_sigs = full_sigs
            cls._cached_title_to_artists = t_map
            return set(full_sigs), dict(t_map)

    @classmethod
    def is_in_library(cls, db, title: str, artist: str = "") -> bool:
        if not title or db is None:
            return False
        na, nt = cls.extract_canonical_parts(title, artist)
        if not nt:
            return False

        full_sigs, t_map = cls._ensure_library_index(db)
        if f"{na}::{nt}" in full_sigs:
            return True

        existing_artists = t_map.get(nt)
        if existing_artists is not None:
            if not na or "" in existing_artists:
                return True
            for ea in existing_artists:
                if ea and (na in ea or ea in na):
                    return True
        return False


# =============================================================================
# 2. SPOTIFY & YOUTUBE ÇÖZÜMLEYİCİ + ITUNES 30 SN ÖN DİNLEME YEDEĞİ
# =============================================================================

_SPOTIFY_URI_RE = re.compile(r"^spotify:(track|album|playlist):([A-Za-z0-9]{10,40})$", re.IGNORECASE)
_SPOTIFY_URL_RE = re.compile(
    r"spotify\.com/(?:intl-[A-Za-z]{2}(?:-[A-Za-z]{2,4})?/)?(?:user/[^/]+/)?(?:embed/)?(track|album|playlist)/([A-Za-z0-9]{10,40})",
    re.IGNORECASE,
)


def parse_spotify_link(raw_link: str) -> Optional[Tuple[str, str]]:
    """
    Spotify link veya URI'sinden ('track'|'album'|'playlist', spotify_id) döndürür.
    Desteklenenler:
      - spotify:track:4cOdK2wGLETKBW3PvgPWqT
      - https://open.spotify.com/intl-tr/track/4cOdK2wGLETKBW3PvgPWqT?si=...
      - https://open.spotify.com/intl-pt-BR/playlist/37i9dQZF1DXcBWIGoYBM5M
    """
    s = (raw_link or "").strip()
    if not s:
        return None
    m_uri = _SPOTIFY_URI_RE.match(s)
    if m_uri:
        return m_uri.group(1).lower(), m_uri.group(2)
    m_url = _SPOTIFY_URL_RE.search(s)
    if m_url:
        return m_url.group(1).lower(), m_url.group(2)
    return None


def extract_spotify_track_id(track_obj: Dict[str, Any], fallback_idx: int = 0) -> str:
    """Spotify Next.js track nesnesinde tr.get('uri') üzerinden gerçek parça ID'sini çıkarır."""
    if not isinstance(track_obj, dict):
        return str(fallback_idx)
    uri = str(track_obj.get("uri") or "").strip()
    if uri:
        m = re.search(r"spotify:track:([A-Za-z0-9]+)", uri, re.IGNORECASE)
        if m:
            return m.group(1)
    tid = str(track_obj.get("id") or "").strip()
    if tid:
        return tid
    return str(fallback_idx)


def resolve_spotify_collection(spotify_url: str) -> Dict[str, Any]:
    """
    Spotify şarkı, albüm veya çalma listesini sertifika doğrulamalı HTTPS (+ isteğe bağlı DoH)
    ile çözümler. Takip & Senkronizasyon için liste meta verisi ve şarkı listesi döndürür.
    """
    parsed = parse_spotify_link(spotify_url)
    if not parsed:
        return {"kind": "", "id": "", "title": "", "cover_url": "", "source_url": spotify_url, "tracks": []}

    e_type, e_id = parsed
    canonical_url = f"https://open.spotify.com/{e_type}/{e_id}"
    embed_url = f"https://open.spotify.com/embed/{e_type}/{e_id}"
    ua_headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    }

    results: List[Dict[str, Any]] = []
    col_title = ""
    col_cover = ""

    try:
        html = ""
        try:
            html = secure_http_get(embed_url, headers=ua_headers, timeout=9.0).decode("utf-8", errors="ignore")
        except Exception as e:
            logger.debug("Spotify embed fetch error (%s): %s", embed_url, e)

        if e_type == "track":
            title = ""
            artist = ""
            cover_url = ""
            dur_sec = 0

            try:
                oe_url = f"https://open.spotify.com/oembed?url={urllib.parse.quote(canonical_url)}"
                oe_raw = secure_http_get(oe_url, headers=ua_headers, timeout=5.5)
                oe_data = json.loads(oe_raw.decode("utf-8"))
                title = (oe_data.get("title") or "").strip()
                artist = (oe_data.get("author_name") or "").strip()
                cover_url = (oe_data.get("thumbnail_url") or "").strip()
            except Exception:
                pass

            if html:
                m_next = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html)
                if m_next:
                    try:
                        data = json.loads(m_next.group(1))
                        entity = data.get("props", {}).get("pageProps", {}).get("state", {}).get("data", {}).get("entity", {})
                        title = title or entity.get("title") or entity.get("name") or ""
                        if not artist:
                            artists_arr = entity.get("artists") or []
                            if isinstance(artists_arr, list) and artists_arr:
                                artist = ", ".join(a.get("name", "") for a in artists_arr if isinstance(a, dict) and a.get("name"))
                            artist = artist or entity.get("subtitle") or ""
                        dur_sec = int(entity.get("duration", 0) / 1000) if entity.get("duration") else dur_sec
                        vis = entity.get("visualIdentity", {})
                        if not cover_url and isinstance(vis, dict) and vis.get("image"):
                            cover_url = vis["image"][0].get("url", "")
                    except Exception:
                        pass

            if not title and html:
                og_title = re.search(r'<meta property="og:title" content="([^"]+)"', html)
                og_desc = re.search(r'<meta property="og:description" content="([^"]+)"', html)
                title = og_title.group(1).strip() if og_title else ""
                if og_desc:
                    parts = [p.strip() for p in re.split(r"[\u00b7\u2022|\-]", og_desc.group(1))]
                    if parts:
                        artist = parts[0]

            if title:
                col_title = title
                col_cover = cover_url
                results.append({
                    "id": f"sp_tr_{e_id}",
                    "spotify_id": e_id,
                    "title": title.strip(),
                    "artist": (artist.replace("\u00a0", " ").strip() if artist else "Bilinmeyen Sanatçı"),
                    "duration": dur_sec,
                    "thumbnail": cover_url,
                    "url": "",
                    "query": f"{artist} - {title}".strip(" -"),
                    "is_spotify": True,
                })
        else:
            m_next = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html) if html else None
            if m_next:
                data = json.loads(m_next.group(1))
                entity = data.get("props", {}).get("pageProps", {}).get("state", {}).get("data", {}).get("entity", {})
                track_list = entity.get("trackList", []) or []
                col_title = (entity.get("title") or entity.get("name") or "Spotify Listesi").strip()
                album_artist = (entity.get("subtitle") or "").replace("\u00a0", " ").strip()
                vis = entity.get("visualIdentity", {})
                if isinstance(vis, dict) and vis.get("image"):
                    col_cover = vis["image"][0].get("url", "")

                for idx, tr in enumerate(track_list):
                    t_title = (tr.get("title") or tr.get("name") or "").strip()
                    t_artist = (tr.get("subtitle") or "").replace("\u00a0", " ").strip() or album_artist or "Sanatçı"
                    dur_sec = int(tr.get("duration", 0) / 1000) if tr.get("duration") else 0
                    real_tr_id = extract_spotify_track_id(tr, fallback_idx=idx)
                    if t_title:
                        results.append({
                            "id": f"sp_{real_tr_id}",
                            "spotify_id": real_tr_id,
                            "title": t_title,
                            "artist": t_artist,
                            "album": col_title if e_type == "album" else "Spotify İndirilenler",
                            "duration": dur_sec,
                            "thumbnail": col_cover,
                            "url": "",
                            "query": f"{t_artist} - {t_title}".strip(" -"),
                            "is_spotify": True,
                        })
    except Exception as e:
        logger.warning("Spotify çözümleme hatası (%s): %s", spotify_url, e)

    return {
        "kind": e_type,
        "id": e_id,
        "title": col_title or "Spotify Listesi",
        "cover_url": col_cover,
        "source_url": canonical_url,
        "platform": "spotify",
        "tracks": results,
    }


def resolve_spotify_url(spotify_url: str) -> List[Dict[str, Any]]:
    """Geriye dönük uyumlu Spotify çözümleyici."""
    return resolve_spotify_collection(spotify_url).get("tracks", [])


def fetch_itunes_preview_url(title: str, artist: str = "") -> Optional[Dict[str, Any]]:
    """
    YouTube akışı alınamadığında anlık 30 sn AAC (256 kbps .m4a) ön dinleme sağlayan iTunes yedeği.
    {'preview_url': ..., 'thumbnail': ..., 'title': ..., 'artist': ...} döndürür.
    """
    q = f"{artist} {title}".strip()
    if not q:
        return None
    try:
        api_url = f"https://itunes.apple.com/search?term={urllib.parse.quote(q)}&entity=song&limit=4"
        raw = secure_http_get(api_url, timeout=4.5)
        data = json.loads(raw.decode("utf-8"))
        want_a, want_t = DownloadDeduplicator.extract_canonical_parts(title, artist)
        best = None
        for item in data.get("results", []) or []:
            prev = item.get("previewUrl")
            if not prev:
                continue
            ga, gt = DownloadDeduplicator.extract_canonical_parts(
                item.get("trackName", ""), item.get("artistName", "")
            )
            if want_t and gt and (want_t == gt or want_t in gt or gt in want_t):
                best = item
                break
            if best is None:
                best = item
        if best and best.get("previewUrl"):
            art = (best.get("artworkUrl100") or "").replace("100x100bb", "600x600bb")
            return {
                "preview_url": best["previewUrl"],
                "thumbnail": art,
                "title": best.get("trackName") or title,
                "artist": best.get("artistName") or artist,
            }
    except Exception as e:
        logger.debug("iTunes preview fallback failed for %s: %s", q, e)
    return None


def resolve_spotify_track_audio(video_data: Dict[str, Any]) -> Dict[str, Any]:
    """Spotify veya Şarkı Tanıma parçası için en uygun YouTube ses kaynağını bulur."""
    if video_data.get("url"):
        return video_data

    title = video_data.get("title", "")
    artist = video_data.get("artist", "")
    queries = [
        video_data.get("query") or f"{artist} - {title}".strip(" -"),
        f"{artist} {title} official audio".strip(),
        f"{title} {artist}".strip(),
    ]
    seen = set()
    uniq_queries = [q for q in queries if q and not (q in seen or seen.add(q))]

    for q in uniq_queries:
        try:
            res = search_youtube(q, max_results=2)
            if res and res[0].get("url"):
                video_data["url"] = res[0]["url"]
                if not video_data.get("thumbnail") and res[0].get("thumbnail"):
                    video_data["thumbnail"] = res[0]["thumbnail"]
                if not video_data.get("duration") and res[0].get("duration"):
                    video_data["duration"] = res[0]["duration"]
                return video_data
        except Exception:
            continue
    return video_data


def is_playlist_url(url: str) -> bool:
    u = (url or "").lower()
    return ("list=" in u or "/playlist" in u or "/album" in u) and ("youtube.com" in u or "youtu.be" in u or "music.youtube.com" in u)


def is_followable_collection_query(query: str) -> bool:
    sp = parse_spotify_link(query)
    if sp and sp[0] in ("playlist", "album"):
        return True
    return is_playlist_url(query)


def search_youtube_with_meta(query: str, max_results: int = 12) -> Dict[str, Any]:
    """
    Hem arama sonuçlarını hem de çalma listesi/albüm üst bilgisini döndürür:
    {'tracks': [...], 'collection': {'followable': bool, 'title': str, 'source_url': str, 'platform': str, 'cover_url': str}}
    """
    import yt_dlp

    q = (query or "").strip()
    if not q:
        return {"tracks": [], "collection": {"followable": False}}

    sp_link = parse_spotify_link(q)
    if sp_link is not None:
        col = resolve_spotify_collection(q)
        sp_tracks = col.get("tracks", [])
        followable = col.get("kind") in ("playlist", "album") and len(sp_tracks) >= 1
        if len(sp_tracks) == 1 and col.get("kind") == "track":
            sp = sp_tracks[0]
            res = search_youtube(sp["query"], max_results=1)
            if res:
                item = dict(res[0])
                item["title"] = sp["title"]
                if sp.get("artist") and sp["artist"] != "Bilinmeyen Sanatçı":
                    item["artist"] = sp["artist"]
                if sp.get("thumbnail"):
                    item["thumbnail"] = sp["thumbnail"]
                return {"tracks": [item], "collection": {"followable": False}}
        return {
            "tracks": sp_tracks,
            "collection": {
                "followable": followable,
                "title": col.get("title", "Spotify Listesi"),
                "source_url": col.get("source_url", q),
                "platform": "spotify",
                "cover_url": col.get("cover_url", ""),
            },
        }

    is_url = bool(re.match(r"^https?://", q, re.IGNORECASE))
    is_yt_pl = is_url and is_playlist_url(q)

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": True if is_yt_pl else (False if is_url else "in_playlist"),
    }

    search_target = q if is_url else f"ytsearch{max_results}:{q}"
    results: List[Dict[str, Any]] = []
    col_title = ""
    col_cover = ""

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(search_target, download=False)
            if not info:
                return {"tracks": [], "collection": {"followable": False}}

            col_title = (info.get("title") or "").strip()
            entries = info.get("entries") if "entries" in info else [info]
            if not entries:
                return {"tracks": [], "collection": {"followable": False}}

            seen_sigs: Set[str] = set()
            for entry in entries:
                if not entry:
                    continue
                raw_title = entry.get("title") or ""
                if raw_title in ("[Deleted video]", "[Private video]"):
                    continue
                uploader = entry.get("uploader") or entry.get("channel") or ""
                duration_sec = int(entry.get("duration") or 0)
                thumbs = entry.get("thumbnails")
                thumb = entry.get("thumbnail") or (thumbs[0].get("url") if thumbs and len(thumbs) > 0 else "")
                if not col_cover and thumb:
                    col_cover = thumb
                vid = entry.get("id") or uuid.uuid4().hex[:10]
                video_url = entry.get("webpage_url") or entry.get("url") or f"https://www.youtube.com/watch?v={vid}"
                if not str(video_url).startswith("http"):
                    video_url = f"https://www.youtube.com/watch?v={vid}"

                cleaned_title, cleaned_artist, _ = parse_filename_fallback(raw_title)
                if not cleaned_artist and uploader:
                    cleaned_artist = DownloadDeduplicator._clean_artist_raw(uploader) or clean_title_string(uploader)

                final_title = cleaned_title or raw_title
                final_artist = cleaned_artist or "Bilinmeyen Sanatçı"

                # Arama sonuçlarında aynı şarkının 3-4 re-upload kopyasını tekilleştir (liste modunda tümünü koru)
                sig = DownloadDeduplicator.compute_signature(final_title, final_artist)
                if not is_yt_pl and sig:
                    if sig in seen_sigs:
                        continue
                    seen_sigs.add(sig)

                results.append({
                    "id": str(vid),
                    "title": final_title,
                    "artist": final_artist,
                    "album": col_title if is_yt_pl and col_title else "İndirilenler",
                    "duration": duration_sec,
                    "thumbnail": thumb,
                    "url": video_url,
                    "raw_title": raw_title,
                    "signature": sig,
                    "is_playlist": False,
                })
    except Exception as e:
        logger.warning("YouTube arama/çözümleme hatası (%s): %s", q, e)

    return {
        "tracks": results,
        "collection": {
            "followable": bool(is_yt_pl and results),
            "title": col_title or "YouTube Listesi",
            "source_url": q,
            "platform": "youtube",
            "cover_url": col_cover,
        },
    }


def search_youtube(query: str, max_results: int = 12) -> List[Dict[str, Any]]:
    return search_youtube_with_meta(query, max_results=max_results).get("tracks", [])


def get_stream_audio_url(video_url: str) -> Optional[str]:
    """YouTube videosunun doğrudan oynatılabilir ses akış linkini alır."""
    import yt_dlp
    ydl_opts = {
        "format": "bestaudio/best",
        "quiet": True,
        "no_warnings": True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=False)
            return info.get("url")
    except Exception as e:
        logger.debug("Akış URL alma hatası: %s", e)
        return None


# =============================================================================
# 3. KESİN İPTAL, SEMAPHORE(2), RANGE-CHUNK & 3X RETRY İNDİRME KUYRUĞU
# =============================================================================

class DownloadCancelledError(Exception):
    """Kullanıcı indirmeyi iptal ettiğinde yt-dlp veya HTTP döngüsünü anında keser."""


def download_url_with_range_retry(url: str, dest_path: Path, cancel_event: threading.Event,
                                  progress_cb=None, max_retries: int = 3, chunk_size: int = 262144) -> Path:
    """
    HTTP Range-chunk devam destekli ve 3x üstel tekrar denemeli (0.5s, 1.2s, 2.5s) doğrudan akış indirici.
    İptal edildiğinde yarım dosyayı anında diskten temizler.
    """
    part_path = dest_path.with_suffix(dest_path.suffix + ".part")
    ctx = get_verified_ssl_context()
    backoffs = [0.5, 1.2, 2.5]

    for attempt in range(max_retries):
        if cancel_event.is_set():
            if part_path.exists():
                part_path.unlink(missing_ok=True)
            raise DownloadCancelledError("İndirme iptal edildi.")

        existing_bytes = part_path.stat().st_size if part_path.exists() else 0
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Pikap/2.5"}
        if existing_bytes > 0:
            headers["Range"] = f"bytes={existing_bytes}-"

        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, context=ctx, timeout=12) as resp:
                status = getattr(resp, "status", 200)
                mode = "ab" if (existing_bytes > 0 and status == 206) else "wb"
                if mode == "wb":
                    existing_bytes = 0
                content_len = int(resp.headers.get("Content-Length") or 0)
                total = (existing_bytes + content_len) if content_len > 0 else 0
                downloaded = existing_bytes

                with open(part_path, mode) as f:
                    while True:
                        if cancel_event.is_set():
                            break
                        chunk = resp.read(chunk_size)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        if progress_cb and total > 0:
                            progress_cb(min(98.0, (downloaded / float(total)) * 100.0))

            if cancel_event.is_set():
                part_path.unlink(missing_ok=True)
                raise DownloadCancelledError("İndirme iptal edildi.")

            if part_path.exists() and part_path.stat().st_size > 0:
                part_path.replace(dest_path)
                return dest_path
        except DownloadCancelledError:
            part_path.unlink(missing_ok=True)
            raise
        except Exception as e:
            if attempt + 1 >= max_retries:
                part_path.unlink(missing_ok=True)
                raise e
            wait_s = backoffs[min(attempt, len(backoffs) - 1)]
            if cancel_event.wait(wait_s):
                part_path.unlink(missing_ok=True)
                raise DownloadCancelledError("İndirme iptal edildi.")

    part_path.unlink(missing_ok=True)
    raise RuntimeError("İndirme tamamlanamadı.")


def _cleanup_job_temp_files(directory: Path, prefix: str):
    """İptal edilen veya hata veren indirmenin tüm geçici (.part, .ytdl, .webm, .m4a, .mp3) dosyalarını siler."""
    if not directory or not directory.exists() or not prefix:
        return
    for p in list(directory.glob(f"{prefix}*")):
        try:
            if p.is_file():
                p.unlink(missing_ok=True)
        except Exception:
            pass


class DownloadWorker(QThread):
    """
    Semaphore(2) destekli, anlık iptal + yarım dosya temizliği + 3x üstel tekrar denemeli
    ve indirme sonunda otomatik .lrc söz önbellekleyen tekil şarkı indirme işçisi.
    """

    progress_updated = Signal(str, int, float)     # (job_id, token, pct)
    download_finished = Signal(str, int, dict)     # (job_id, token, result_meta)
    download_failed = Signal(str, int, str)        # (job_id, token, error_msg)
    download_cancelled = Signal(str, int)          # (job_id, token)

    def __init__(self, job_id: str, token: int, video_data: Dict[str, Any],
                 library_dir: Path, covers_dir: Path,
                 semaphore: Optional[threading.Semaphore] = None,
                 parent=None):
        super().__init__(parent)
        self.job_id = str(job_id)
        self.token = int(token)
        self.video_data = dict(video_data)
        self.library_dir = library_dir
        self.covers_dir = covers_dir
        self.semaphore = semaphore
        self.cancel_event = threading.Event()
        self._staging_prefix = f".pikap_tmp_{self.job_id}_"

    def cancel(self):
        self.cancel_event.set()
        self.token = -1  # Geç gelen tüm sinyalleri geçersiz kıl

    def _emit_progress(self, tok: int, pct: float):
        if not self.cancel_event.is_set() and self.token == tok:
            self.progress_updated.emit(self.job_id, tok, float(pct))

    def run(self):
        import yt_dlp

        my_tok = self.token
        acquired = False
        try:
            # Semaphore(2) sırasını bekle (beklerken iptal edilirse hiç başlamadan çık)
            if self.semaphore is not None:
                while not acquired:
                    if self.cancel_event.is_set():
                        self.download_cancelled.emit(self.job_id, my_tok)
                        return
                    acquired = self.semaphore.acquire(timeout=0.15)

            if self.cancel_event.is_set():
                self.download_cancelled.emit(self.job_id, my_tok)
                return

            # Spotify / Şarkı Tanıma kaydı ise YouTube ses kaynağını çöz
            if not self.video_data.get("url"):
                self._emit_progress(my_tok, 4.0)
                self.video_data = resolve_spotify_track_audio(self.video_data)
                if self.cancel_event.is_set():
                    self.download_cancelled.emit(self.job_id, my_tok)
                    return
                if not self.video_data.get("url"):
                    title = self.video_data.get("title", "")
                    artist = self.video_data.get("artist", "")
                    if not self.cancel_event.is_set() and self.token == my_tok:
                        self.download_failed.emit(
                            self.job_id, my_tok,
                            f"'{title}' - {artist} için indirilebilir ses kaynağı bulunamadı."
                        )
                    return

            title = (self.video_data.get("title") or "Şarkı").strip()
            artist = (self.video_data.get("artist") or "Sanatçı").strip()
            clean_name = re.sub(r'[\\/*?:"<>|]', "", f"{artist} - {title}".strip(" -")).strip() or f"track_{self.job_id}"

            out_template = str(self.library_dir / f"{self._staging_prefix}%(ext)s")

            def hook(d):
                if self.cancel_event.is_set() or self.token != my_tok:
                    raise DownloadCancelledError("İndirme kullanıcı tarafından iptal edildi.")
                st = d.get("status")
                if st == "downloading":
                    total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                    downloaded = d.get("downloaded_bytes") or 0
                    if total > 0:
                        self._emit_progress(my_tok, min(95.0, (downloaded / float(total)) * 95.0))
                elif st == "finished":
                    self._emit_progress(my_tok, 97.0)

            ydl_opts: Dict[str, Any] = {
                "format": "bestaudio/best",
                "outtmpl": out_template,
                "progress_hooks": [hook],
                "quiet": True,
                "no_warnings": True,
                "continuedl": True,          # Range-chunk kaldığı yerden devam
                "http_chunk_size": 1048576,  # 1 MB HTTP Range parçaları (hızlı iptal + akıcı ilerleme)
                "retries": 3,
                "fragment_retries": 3,
            }

            if FFMPEG_PATH and os.path.exists(FFMPEG_PATH):
                ydl_opts["ffmpeg_location"] = FFMPEG_PATH
                ydl_opts["postprocessors"] = [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "320",
                }]

            # 3x Üstel Tekrar Deneme (Exponential Backoff Retry)
            backoffs = [0.6, 1.4, 2.8]
            last_err: Optional[Exception] = None
            for attempt in range(3):
                if self.cancel_event.is_set() or self.token != my_tok:
                    _cleanup_job_temp_files(self.library_dir, self._staging_prefix)
                    self.download_cancelled.emit(self.job_id, my_tok)
                    return
                try:
                    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                        ydl.extract_info(self.video_data.get("url"), download=True)
                    last_err = None
                    break
                except DownloadCancelledError:
                    _cleanup_job_temp_files(self.library_dir, self._staging_prefix)
                    self.download_cancelled.emit(self.job_id, my_tok)
                    return
                except Exception as e:
                    if self.cancel_event.is_set() or "iptal" in str(e).lower():
                        _cleanup_job_temp_files(self.library_dir, self._staging_prefix)
                        self.download_cancelled.emit(self.job_id, my_tok)
                        return
                    last_err = e
                    if attempt < 2:
                        if self.cancel_event.wait(backoffs[attempt]):
                            _cleanup_job_temp_files(self.library_dir, self._staging_prefix)
                            self.download_cancelled.emit(self.job_id, my_tok)
                            return

            if self.cancel_event.is_set() or self.token != my_tok:
                _cleanup_job_temp_files(self.library_dir, self._staging_prefix)
                self.download_cancelled.emit(self.job_id, my_tok)
                return

            if last_err is not None:
                _cleanup_job_temp_files(self.library_dir, self._staging_prefix)
                self.download_failed.emit(self.job_id, my_tok, str(last_err))
                return

            # Geçici dosyayı nihai dosya adına taşı (.part / .ytdl hariç)
            staged_file: Optional[Path] = None
            for cand in self.library_dir.glob(f"{self._staging_prefix}*"):
                if cand.is_file() and not cand.name.endswith((".part", ".ytdl")):
                    staged_file = cand
                    break

            if not staged_file or not staged_file.exists():
                _cleanup_job_temp_files(self.library_dir, self._staging_prefix)
                self.download_failed.emit(self.job_id, my_tok, "İndirilen ses dosyası oluşturulamadı.")
                return

            ext = staged_file.suffix or ".mp3"
            final_dest = self.library_dir / f"{clean_name}{ext}"
            counter = 1
            while final_dest.exists():
                final_dest = self.library_dir / f"{clean_name} ({counter}){ext}"
                counter += 1
            staged_file.replace(final_dest)
            _cleanup_job_temp_files(self.library_dir, self._staging_prefix)

            # Kapak indir
            cover_path = None
            thumb_url = self.video_data.get("thumbnail")
            if thumb_url and not self.cancel_event.is_set():
                try:
                    cover_dest = self.covers_dir / f"dl_{self.job_id}.jpg"
                    raw_cov = secure_http_get(thumb_url, timeout=7.0)
                    if raw_cov:
                        cover_dest.write_bytes(raw_cov)
                        cover_path = str(cover_dest)
                except Exception:
                    pass

            # Meta veri + kapağı dosyaya göm
            album_val = self.video_data.get("album") or "İndirilenler"
            try:
                cov_bytes = Path(cover_path).read_bytes() if (cover_path and os.path.exists(cover_path)) else None
                from tagger import write_metadata_to_file
                write_metadata_to_file(str(final_dest), title, artist, album_val, cov_bytes)
            except Exception as e_tag:
                logger.debug("Etiket gömme uyarısı: %s", e_tag)

            dur_sec = int(self.video_data.get("duration") or 0)
            duration_ms = dur_sec * 1000
            if duration_ms <= 0:
                try:
                    from tagger import read_track_metadata
                    rm = read_track_metadata(str(final_dest), self.covers_dir)
                    duration_ms = int(rm.get("duration") or 0)
                    dur_sec = duration_ms // 1000
                except Exception:
                    pass

            # İndirme tamamlandığında otomatik arka plan senkron .lrc indir
            self._auto_cache_lrc_async(final_dest, title, artist, dur_sec)

            result_meta = {
                "job_id": self.job_id,
                "title": title,
                "artist": artist,
                "album": album_val,
                "duration": duration_ms,
                "file_path": str(final_dest),
                "original_name": final_dest.name,
                "file_size": final_dest.stat().st_size,
                "cover_path": cover_path,
                "signature": DownloadDeduplicator.compute_signature(title, artist),
            }

            if not self.cancel_event.is_set() and self.token == my_tok:
                self.progress_updated.emit(self.job_id, my_tok, 100.0)
                self.download_finished.emit(self.job_id, my_tok, result_meta)
            else:
                # Son anda iptal edildiyse oluşturulan dosyayı da temizle
                try:
                    final_dest.unlink(missing_ok=True)
                except Exception:
                    pass
                self.download_cancelled.emit(self.job_id, my_tok)

        finally:
            if acquired and self.semaphore is not None:
                self.semaphore.release()

    @staticmethod
    def _auto_cache_lrc_async(audio_path: Path, title: str, artist: str, dur_sec: int):
        def _lrc_task():
            try:
                lrc_dest = audio_path.with_suffix(".lrc")
                if lrc_dest.exists():
                    return
                from lyrics_fetcher import fetch_online_lyrics
                txt = fetch_online_lyrics(title, artist, dur_sec)
                if txt and audio_path.exists():
                    lrc_dest.write_text(txt, encoding="utf-8")
            except Exception:
                pass

        threading.Thread(target=_lrc_task, daemon=True).start()


class DownloadQueueManager(QObject):
    """
    Semaphore(2) eşzamanlılık sınırlı, tekilleştirmeli (aynı şarkı kuyrukta veya kitaplıkta ise reddeder)
    ve gecikmeli sinyal korumalı (token) merkezi indirme yöneticisi.
    """

    job_added = Signal(dict)                  # job_record
    job_progress = Signal(str, float)         # (job_id, pct)
    job_completed = Signal(str, dict)         # (job_id, result_meta)
    job_failed = Signal(str, str)             # (job_id, error_msg)
    job_cancelled = Signal(str)               # job_id
    job_removed = Signal(str)                 # job_id
    jobs_changed = Signal()

    def __init__(self, db, max_concurrent: int = 2, parent=None):
        super().__init__(parent)
        self.db = db
        self._semaphore = threading.Semaphore(max(1, int(max_concurrent)))
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._workers: Dict[str, DownloadWorker] = {}
        self._active_signatures: Dict[str, str] = {}  # signature -> job_id
        self._token_seq: int = 100

    def get_jobs(self) -> List[Dict[str, Any]]:
        return list(self._jobs.values())

    def is_signature_queued_or_active(self, sig: str) -> bool:
        if not sig:
            return False
        jid = self._active_signatures.get(sig)
        if not jid:
            return False
        rec = self._jobs.get(jid)
        return bool(rec and rec.get("status") in ("queued", "downloading"))

    def enqueue(self, video_data: Dict[str, Any]) -> Tuple[str, Optional[str]]:
        """
        Şarkıyı indirme kuyruğuna ekler.
        Dönüş: (durum_kodu, job_id)
          - ('already_in_library', None)
          - ('already_active', mevcut_job_id)
          - ('enqueued', yeni_job_id)
        """
        title = video_data.get("title") or ""
        artist = video_data.get("artist") or ""
        sig = DownloadDeduplicator.compute_signature(title, artist)

        if DownloadDeduplicator.is_in_library(self.db, title, artist):
            return ("already_in_library", None)

        if sig and self.is_signature_queued_or_active(sig):
            return ("already_active", self._active_signatures.get(sig))

        self._token_seq += 1
        tok = self._token_seq
        job_id = uuid.uuid4().hex[:10]
        rec = {
            "job_id": job_id,
            "token": tok,
            "signature": sig,
            "title": title or "Şarkı",
            "artist": artist or "",
            "thumbnail": video_data.get("thumbnail") or "",
            "status": "downloading",  # "downloading" | "completed" | "failed" | "cancelled"
            "progress": 2.0,
            "error": "",
            "video_data": dict(video_data),
        }
        self._jobs[job_id] = rec
        if sig:
            self._active_signatures[sig] = job_id

        worker = DownloadWorker(
            job_id=job_id,
            token=tok,
            video_data=video_data,
            library_dir=self.db.library_dir,
            covers_dir=self.db.covers_dir,
            semaphore=self._semaphore,
            parent=self,
        )
        worker.progress_updated.connect(self._on_worker_progress)
        worker.download_finished.connect(self._on_worker_finished)
        worker.download_failed.connect(self._on_worker_failed)
        worker.download_cancelled.connect(self._on_worker_cancelled)
        self._workers[job_id] = worker

        self.job_added.emit(dict(rec))
        self.jobs_changed.emit()
        worker.start()
        return ("enqueued", job_id)

    def enqueue_batch(self, items: List[Dict[str, Any]]) -> Dict[str, int]:
        """Toplu indirmede mevcut ve aktif şarkıları otomatik atlayıp istatistik döndürür."""
        stats = {"enqueued": 0, "skipped_library": 0, "skipped_active": 0}
        for vd in items:
            code, _ = self.enqueue(vd)
            if code == "enqueued":
                stats["enqueued"] += 1
            elif code == "already_in_library":
                stats["skipped_library"] += 1
            else:
                stats["skipped_active"] += 1
        return stats

    def cancel_job(self, job_id: str) -> bool:
        rec = self._jobs.get(job_id)
        if not rec:
            return False
        rec["token"] = -1  # Eski worker sinyallerini kesin reddet
        sig = rec.get("signature") or ""
        if sig and self._active_signatures.get(sig) == job_id:
            self._active_signatures.pop(sig, None)

        worker = self._workers.get(job_id)
        if worker is not None:
            worker.cancel()
            _cleanup_job_temp_files(self.db.library_dir, worker._staging_prefix)

        if rec["status"] in ("queued", "downloading"):
            rec["status"] = "cancelled"
            rec["progress"] = 0.0
            self.job_cancelled.emit(job_id)
            self.jobs_changed.emit()
        return True

    def remove_job(self, job_id: str):
        """Kartı İndirilenler listesinden siler (aktifse önce iptal edip yarım dosyasını temizler)."""
        rec = self._jobs.get(job_id)
        if not rec:
            return
        if rec["status"] in ("queued", "downloading"):
            self.cancel_job(job_id)
        sig = rec.get("signature") or ""
        if sig and self._active_signatures.get(sig) == job_id:
            self._active_signatures.pop(sig, None)
        self._jobs.pop(job_id, None)
        self._workers.pop(job_id, None)
        self.job_removed.emit(job_id)
        self.jobs_changed.emit()

    def clear_finished_jobs(self) -> int:
        """Tamamlanan, iptal edilen veya hata veren kayıtları temizler; aktif indirmelere dokunmaz."""
        to_del = [
            jid for jid, rec in self._jobs.items()
            if rec.get("status") in ("completed", "cancelled", "failed")
        ]
        for jid in to_del:
            self.remove_job(jid)
        return len(to_del)

    def clear_all_jobs(self) -> int:
        """Aktif olanları iptal edip tüm İndirilenler listesini temizler."""
        all_ids = list(self._jobs.keys())
        for jid in all_ids:
            self.remove_job(jid)
        return len(all_ids)

    def _on_worker_progress(self, job_id: str, token: int, pct: float):
        rec = self._jobs.get(job_id)
        if not rec or rec.get("token") != token or rec.get("status") != "downloading":
            return
        rec["progress"] = pct
        self.job_progress.emit(job_id, pct)

    def _on_worker_finished(self, job_id: str, token: int, meta: dict):
        rec = self._jobs.get(job_id)
        if not rec or rec.get("token") != token or rec.get("status") != "downloading":
            # İptal edilmiş işin geç bitişi -> dosyayı sil
            fp = meta.get("file_path")
            if fp and os.path.exists(fp):
                try:
                    os.remove(fp)
                except Exception:
                    pass
            return

        sig = rec.get("signature") or ""
        if sig and self._active_signatures.get(sig) == job_id:
            self._active_signatures.pop(sig, None)

        rec["status"] = "completed"
        rec["progress"] = 100.0

        row_id = self.db.add_song(
            title=meta["title"],
            artist=meta["artist"],
            album=meta["album"],
            duration=meta["duration"],
            file_path=meta["file_path"],
            original_name=meta["original_name"],
            file_size=meta["file_size"],
            cover_path=meta.get("cover_path"),
        )
        DownloadDeduplicator.invalidate_cache()
        if row_id:
            meta["id"] = row_id
        self.job_completed.emit(job_id, meta)
        self.jobs_changed.emit()

    def _on_worker_failed(self, job_id: str, token: int, err: str):
        rec = self._jobs.get(job_id)
        if not rec or rec.get("token") != token or rec.get("status") != "downloading":
            return
        sig = rec.get("signature") or ""
        if sig and self._active_signatures.get(sig) == job_id:
            self._active_signatures.pop(sig, None)
        rec["status"] = "failed"
        rec["error"] = err
        self.job_failed.emit(job_id, err)
        self.jobs_changed.emit()

    def _on_worker_cancelled(self, job_id: str, token: int):
        rec = self._jobs.get(job_id)
        if not rec:
            return
        sig = rec.get("signature") or ""
        if sig and self._active_signatures.get(sig) == job_id:
            self._active_signatures.pop(sig, None)
        if rec["status"] != "cancelled":
            rec["status"] = "cancelled"
            rec["progress"] = 0.0
            self.job_cancelled.emit(job_id)
            self.jobs_changed.emit()
