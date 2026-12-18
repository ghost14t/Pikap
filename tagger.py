"""
Pikap - Meta Veri Okuma, Dosya Adı Temizleme ve Dinamik Renk Çıkarımı
Apple Music ve Spotify standartlarında başlık ayrıştırma ve kapak rengi analizi.
"""

import os
import re
import hashlib
from pathlib import Path
from typing import Optional, Tuple, Dict, Any, List

from PySide6.QtGui import QImage, QColor, QPainter, QFont, QPen, QBrush, QLinearGradient, QPixmap
from PySide6.QtCore import Qt, QRectF, QPointF, QRect

# Desteklenen ses formatları
SUPPORTED_EXTENSIONS = {".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac"}


def is_supported_file(file_path: str) -> bool:
    """Dosyanın desteklenen bir ses formatında olup olmadığını kontrol eder."""
    return Path(file_path).suffix.lower() in SUPPORTED_EXTENSIONS


def _tr_lower_str(s: str) -> str:
    return (
        s.replace("İ", "i")
        .replace("I", "ı")
        .replace("Ş", "ş")
        .replace("Ğ", "ğ")
        .replace("Ü", "ü")
        .replace("Ö", "ö")
        .replace("Ç", "ç")
        .lower()
    )


_TR_SPECIFIC_CHARS = set("çğıöşüÇĞİÖŞÜ")


def tr_capitalize(word: str, turkish_i: bool = True) -> str:
    """Türkçe i->İ (turkish_i=True iken) ve ı->I kuralına uygun kelime baş harfi büyütme."""
    if not word:
        return ""
    first = word[0]
    if first == "i":
        up = "İ" if turkish_i else "I"
    elif first == "ı":
        up = "I"
    else:
        up = first.upper()
    return up + _tr_lower_str(word[1:])


def _clean_embedded_tag_value(text: str) -> str:
    """Gömülü etiketlerde (ID3/MP4/FLAC) başlık içeriğini bozmadan sadece kontrol karakterlerini temizler."""
    if not text:
        return ""
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
    return re.sub(r"\s+", " ", s).strip()


def clean_title_string(text: str) -> str:
    """
    Yalnızca dosya adından türetilen başlıklardaki gürültüleri temizler.
    ("Rip It Up", "Clean Bandit" gibi sanatçı/şarkı adlarını bozmaz; 'rip', 'clean', 'hq' vb. sadece parantez içinde silinir.)
    """
    if not text:
        return ""

    t = text.replace("_", " ")

    patterns = [
        r"[\(\[\{]\s*(?:official\s*(?:video|audio|lyrics|music\s*video)?|lyric\s*video|audio|video|lyrics)\s*[\)\]\}]",
        r"[\(\[\{]\s*(?:mp3|flac|wav|320\s*kbps|128\s*kbps|256\s*kbps|hq|hd|4k|rip|hifi|remastered|explicit|clean)\s*[\)\]\}]",
        r"[\(\[\{]\s*(?:mp3\.pm|tamindir|tubidy|savefrom|vevo|youtube|spotify|soundcloud)[\w\.\s\-]*[\)\]\}]",
        r"(?:www\.[a-z0-9\-]+\.[a-z]{2,4}|[a-z0-9\-]+\.(?:com|org|net|pm|ru|io|to))\b",
        r"\b(?:320kbps|128kbps|x264|1080p|720p)\b",
    ]
    for p in patterns:
        t = re.sub(p, "", t, flags=re.IGNORECASE)

    t = re.sub(r"[\(\[\{]\s*[\)\]\}]", "", t)
    t = re.sub(r"\s+", " ", t).strip(" -_.,;:")

    has_tr = any(ch in _TR_SPECIFIC_CHARS for ch in text)
    words = t.split()
    capitalized = []
    minor_words = {"ve", "ile", "de", "da", "and", "or", "the", "in", "on", "at", "to", "for", "of", "a", "an"}
    for idx, w in enumerate(words):
        lw = _tr_lower_str(w)
        if idx > 0 and lw in minor_words:
            capitalized.append(lw)
        else:
            capitalized.append(tr_capitalize(w, turkish_i=has_tr) if w.islower() else w)

    return " ".join(capitalized)


def parse_filename_fallback(filename: str) -> Tuple[str, str, str]:
    """
    Etiket bulunamadığında dosya adını zekice çözümler.
    Önce boşluklu ayraçlar (" - ", " – ", " — ", "_-_") aranır; böylece
    "Jay-Z - Empire State of Mind" -> Sanatçı: Jay-Z, Başlık: Empire State of Mind olarak korunur.
    """
    stem = Path(filename).stem.strip()
    stem = re.sub(r"^\d+[\.\s\-_]+\s*", "", stem)

    spaced_sep = re.compile(r"(?:\s+[-–—]\s+|_+[-–—]_+)")
    if spaced_sep.search(stem):
        raw_parts = spaced_sep.split(stem)
    elif stem.count("-") == 1 and " " not in stem:
        raw_parts = stem.split("-")
    else:
        raw_parts = [stem]

    parts = [clean_title_string(p) for p in raw_parts if clean_title_string(p)]

    if len(parts) >= 2:
        artist = parts[0]
        title = parts[1]

        if artist and _tr_lower_str(artist) in _tr_lower_str(title) and _tr_lower_str(artist) != _tr_lower_str(title):
            pattern = re.compile(re.escape(artist), re.IGNORECASE)
            cleaned_t = clean_title_string(pattern.sub("", title))
            if cleaned_t:
                title = cleaned_t

        album = clean_title_string(parts[2]) if len(parts) >= 3 else ""
        return title or "Bilinmeyen Başlık", artist, album

    elif len(parts) == 1:
        return parts[0], "", ""

    return clean_title_string(stem), "", ""


def extract_embedded_cover(mutagen_file, covers_dir: Path, hash_key: str) -> Optional[str]:
    """Mutagen dosyasından gömülü kapak resmini çıkartıp diske kaydeder."""
    cover_data = None
    ext = "jpg"

    try:
        # ID3 (MP3, WAV)
        if hasattr(mutagen_file, "tags") and mutagen_file.tags:
            tags = mutagen_file.tags
            for key in tags.keys():
                if key.startswith("APIC"):
                    apic = tags[key]
                    cover_data = apic.data
                    if "png" in getattr(apic, "mime", "").lower():
                        ext = "png"
                    break

        # FLAC
        if cover_data is None and hasattr(mutagen_file, "pictures") and mutagen_file.pictures:
            pic = mutagen_file.pictures[0]
            cover_data = pic.data
            if "png" in getattr(pic, "mime", "").lower():
                ext = "png"

        # MP4 / M4A / AAC
        if cover_data is None and hasattr(mutagen_file, "tags") and mutagen_file.tags:
            covs = mutagen_file.tags.get("covr")
            if covs and len(covs) > 0:
                cover_data = bytes(covs[0])
                ext = "jpg"

        # OGG / OPUS (METADATA_BLOCK_PICTURE)
        if cover_data is None and hasattr(mutagen_file, "get"):
            pics = mutagen_file.get("metadata_block_picture")
            if pics:
                import base64
                from mutagen.flac import Picture
                pic = Picture(base64.b64decode(pics[0]))
                cover_data = pic.data
                if "png" in getattr(pic, "mime", "").lower():
                    ext = "png"

        if cover_data:
            out_filename = f"{hash_key}.{ext}"
            out_path = covers_dir / out_filename
            if not out_path.exists():
                with open(out_path, "wb") as f:
                    f.write(cover_data)
            return str(out_path)

    except Exception:
        pass

    return None


def generate_modern_cover(title: str, artist: str, covers_dir: Path, hash_key: str) -> str:
    """
    Kapak resmi olmayan şarkılar için Apple Music / Spotify tarzı
    zarif, minimalist, derin gradyanlı ve tipografik kapak oluşturur.
    """
    out_path = covers_dir / f"gen_{hash_key}.png"
    if out_path.exists():
        return str(out_path)

    size = 400
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)

    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    # Başlıktan tutarlı renk paleti üret
    h_val = int(hashlib.md5(f"{title}_{artist}".encode("utf-8")).hexdigest()[:6], 16)
    hue1 = (h_val % 360)
    hue2 = (hue1 + 45) % 360

    c1 = QColor.fromHsv(hue1, 180, 70)
    c2 = QColor.fromHsv(hue2, 220, 25)

    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, c1)
    grad.setColorAt(1.0, c2)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(grad))
    painter.drawRoundedRect(QRectF(0, 0, size, size), 16, 16)

    # Minimal geometrik doku
    painter.setPen(QPen(QColor(255, 255, 255, 12), 1.5))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(size * 0.75, size * 0.25), 120, 120)
    painter.drawEllipse(QPointF(size * 0.25, size * 0.75), 180, 180)

    # Baş harf
    initial = (title[:1] if title else "P").upper()
    font = QFont("Segoe UI", 110, QFont.Weight.Bold)
    painter.setFont(font)
    painter.setPen(QColor(255, 255, 255, 210))
    painter.drawText(QRectF(0, size * 0.15, size, size * 0.5), Qt.AlignmentFlag.AlignCenter, initial)

    # Alt başlık ve sanatçı
    sub_font = QFont("Segoe UI", 14, QFont.Weight.DemiBold)
    painter.setFont(sub_font)
    painter.setPen(QColor(255, 255, 255, 220))
    display_title = title if len(title) <= 24 else title[:22] + "…"
    painter.drawText(QRectF(20, size * 0.72, size - 40, 24), Qt.AlignmentFlag.AlignCenter, display_title)

    art_font = QFont("Segoe UI", 11, QFont.Weight.Normal)
    painter.setFont(art_font)
    painter.setPen(QColor(255, 255, 255, 140))
    display_artist = artist if artist else "Pikap"
    if len(display_artist) > 28:
        display_artist = display_artist[:26] + "…"
    painter.drawText(QRectF(20, size * 0.81, size - 40, 20), Qt.AlignmentFlag.AlignCenter, display_artist)

    painter.end()

    img.save(str(out_path), "PNG")
    return str(out_path)


def extract_dominant_color(image_path: Optional[str]) -> QColor:
    """
    36 kutulu (10° aralıklı) doygunluk/parlaklık ağırlıklı ton histogramı ile
    kapak resminden en gerçekçi ve estetik baskın vurgu rengini çıkarır.
    """
    default_color = QColor("#FF4D5E")
    if not image_path or not os.path.exists(image_path):
        return default_color

    img = QImage(image_path)
    if img.isNull():
        return default_color

    small = img.scaled(36, 36, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    bin_weights = [0.0] * 36
    bin_r = [0.0] * 36
    bin_g = [0.0] * 36
    bin_b = [0.0] * 36

    for y in range(small.height()):
        for x in range(small.width()):
            c = small.pixelColor(x, y)
            s = c.saturationF()
            v = c.valueF()
            hue_deg = c.hue()
            if hue_deg < 0 or v < 0.18 or v > 0.96 or s < 0.20:
                continue
            b_idx = min(35, hue_deg // 10)
            w = (s * 1.6) + (v * 0.7)
            bin_weights[b_idx] += w
            bin_r[b_idx] += c.red() * w
            bin_g[b_idx] += c.green() * w
            bin_b[b_idx] += c.blue() * w

    best_bin = max(range(36), key=lambda i: bin_weights[i])
    total_w = bin_weights[best_bin]
    if total_w <= 0.0:
        return default_color

    avg_c = QColor(
        int(round(bin_r[best_bin] / total_w)),
        int(round(bin_g[best_bin] / total_w)),
        int(round(bin_b[best_bin] / total_w)),
    )
    hue = avg_c.hue() if avg_c.hue() >= 0 else 350
    sat = int(max(140, min(230, avg_c.saturation())))
    val = int(max(200, min(255, avg_c.value())))
    return QColor.fromHsv(hue, sat, val)


def _fix_legacy_encoding(text: str) -> str:
    """Eski ISO-8859-9 / cp1254 veya bozuk UTF-8 Türkçe karakter kodlamalarını düzeltir."""
    if not text:
        return ""
    # Latin-1 olarak okunmuş cp1254/iso-8859-9 karakterleri (ör. þ -> ş, ð -> ğ, ý -> ı)
    legacy_markers = ("þ", "Þ", "ð", "Ð", "ý", "Ý")
    if any(ch in text for ch in legacy_markers):
        try:
            text = text.encode("latin-1", errors="ignore").decode("cp1254", errors="ignore")
        except Exception:
            pass
    # UTF-8 mojibake kontrolü (ör. Ã§ -> ç, ÅŸ -> ş, Ä± -> ı, Ã‡ -> Ç)
    if any(seq in text for seq in ("Ã", "Ä", "Å")):
        for enc in ("cp1252", "latin-1"):
            try:
                fixed = text.encode(enc, errors="strict").decode("utf-8", errors="strict")
                if fixed:
                    text = fixed
                    break
            except Exception:
                continue
    return text.strip()[:220]


def read_track_metadata(file_path: str, covers_dir: Path) -> Dict[str, Any]:
    """
    Ses dosyasının meta verilerini (ID3/FLAC/M4A) okur.
    Etiket yoksa temiz dosya adı çözümlemesi yapar; bozuk/eski kodlamalara dayanıklıdır.
    """
    p = Path(file_path)
    if not p.is_file():
        return {
            "title": p.stem[:200],
            "artist": "",
            "album": "",
            "duration": 0,
            "year": "",
            "genre": "",
            "bitrate": 0,
            "cover_path": None,
        }

    try:
        file_size = p.stat().st_size
    except OSError:
        file_size = 0
    hash_key = hashlib.md5(f"{p.name}_{file_size}".encode("utf-8", errors="ignore")).hexdigest()

    title: Optional[str] = None
    artist: Optional[str] = None
    album: Optional[str] = None
    year: str = ""
    genre: str = ""
    bitrate: int = 0
    duration: int = 0
    cover_path: Optional[str] = None

    try:
        import mutagen
        mf = mutagen.File(str(p))

        if mf is not None:
            # Süre (milisaniye)
            if hasattr(mf.info, "length") and mf.info.length:
                duration = int(mf.info.length * 1000)
            if hasattr(mf.info, "bitrate") and mf.info.bitrate:
                bitrate = int(mf.info.bitrate // 1000)

            # Etiketler
            tags = getattr(mf, "tags", None) or {}

            def _extract_tag(keys) -> str:
                for k in keys:
                    try:
                        val = tags.get(k)
                        if val:
                            raw = str(val[0] if isinstance(val, (list, tuple)) else val)
                            return _fix_legacy_encoding(raw)
                    except Exception:
                        continue
                return ""

            t_raw = _extract_tag(("TIT2", "title", "\xa9nam", "TITLE"))
            if t_raw:
                title = _clean_embedded_tag_value(t_raw) or None

            a_raw = _extract_tag(("TPE1", "artist", "\xa9ART", "ARTIST", "TPE2"))
            if a_raw:
                artist = _clean_embedded_tag_value(a_raw) or None

            alb_raw = _extract_tag(("TALB", "album", "\xa9alb", "ALBUM"))
            if alb_raw:
                album = _clean_embedded_tag_value(alb_raw) or None

            y_raw = _extract_tag(("TDRC", "TYER", "date", "\xa9day", "DATE"))
            if y_raw:
                m_y = re.search(r"\d{4}", y_raw)
                year = m_y.group(0) if m_y else y_raw[:10]

            genre = _extract_tag(("TCON", "genre", "\xa9gen", "GENRE"))[:60]

            # Gömülü kapak resmi
            try:
                cover_path = extract_embedded_cover(mf, covers_dir, hash_key)
            except Exception:
                cover_path = None

    except Exception:
        pass

    # Etiket eksikse dosya adından zekice çıkar
    fb_title, fb_artist, fb_album = parse_filename_fallback(p.name)

    if not title:
        title = _fix_legacy_encoding(fb_title or p.stem)
    if not artist and fb_artist:
        artist = _fix_legacy_encoding(fb_artist)
    if not album and fb_album:
        album = _fix_legacy_encoding(fb_album)

    # Kapak resmi yoksa minimalist modern kapak çiz
    if not cover_path:
        try:
            cover_path = generate_modern_cover(title, artist or "", covers_dir, hash_key)
        except Exception:
            cover_path = None

    return {
        "title": (title or "Bilinmeyen Başlık")[:220],
        "artist": (artist or "")[:220],
        "album": (album or "")[:220],
        "duration": duration,
        "year": year,
        "genre": genre,
        "bitrate": bitrate,
        "cover_path": cover_path,
    }


_ENHANCED_WORD_TAG_RE = re.compile(r"<(\d{1,3}):(\d{2})(?:[\.:](\d{1,3}))?>")


def parse_enhanced_lrc_words(raw_text: str) -> List[Tuple[int, str]]:
    """Enhanced LRC (<mm:ss.xx>kelime) satırındaki kelime bazlı zaman damgalarını ayrıştırır."""
    matches = list(_ENHANCED_WORD_TAG_RE.finditer(raw_text or ""))
    if not matches:
        return []
    words: List[Tuple[int, str]] = []
    for idx, m in enumerate(matches):
        mins = int(m.group(1))
        secs = int(m.group(2))
        frac = m.group(3) or "0"
        ms = int(frac) * 100 if len(frac) == 1 else (int(frac) * 10 if len(frac) == 2 else int(frac[:3]))
        ts_ms = (mins * 60 + secs) * 1000 + ms
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw_text)
        w_txt = raw_text[start:end].strip()
        if w_txt:
            words.append((ts_ms, w_txt))
    return words


def _parse_lrc_text(content: str) -> Tuple[bool, list]:
    """Standart [mm:ss.xx] ve Enhanced LRC (<mm:ss.xx>) destekli LRC ayrıştırıcı."""
    if not content:
        return False, []
    content = content.lstrip("\ufeff")
    synced_lines = []
    meta_re = re.compile(r"^\[(?:ar|ti|al|au|by|offset|length|re|ve)\s*:.*\]$", re.IGNORECASE)
    tag_re = re.compile(r"\[(\d{1,3}):(\d{2})(?:[\.:](\d{1,3}))?\]")

    plain_candidates = []
    for raw_line in content.splitlines():
        s = raw_line.strip()
        if not s or meta_re.match(s):
            continue
        matches = list(tag_re.finditer(s))
        if matches:
            raw_body = tag_re.sub("", s).strip()
            clean_body = _ENHANCED_WORD_TAG_RE.sub("", raw_body)
            clean_body = re.sub(r"\s+", " ", clean_body).strip()
            for m in matches:
                mins = int(m.group(1))
                secs = int(m.group(2))
                frac = m.group(3) or "0"
                if len(frac) == 1:
                    ms = int(frac) * 100
                elif len(frac) == 2:
                    ms = int(frac) * 10
                else:
                    ms = int(frac[:3])
                ts_ms = (mins * 60 + secs) * 1000 + ms
                synced_lines.append((ts_ms, clean_body))
        else:
            plain_candidates.append(s)

    if synced_lines:
        synced_lines.sort(key=lambda x: x[0])
        return True, synced_lines
    return False, plain_candidates


def get_track_lyrics(file_path: str) -> Tuple[bool, list]:
    """
    Şarkı dosyasının yanındaki .lrc dosyasını (utf-8-sig / cp1254) veya gömülü sözleri okur.
    Tek satırda çoklu zaman damgalarını destekler, meta satırlarını yok sayar.
    """
    if not file_path:
        return False, []
    p = Path(file_path)
    lrc_file = p.with_suffix(".lrc")

    if lrc_file.exists():
        content = None
        for enc in ("utf-8-sig", "cp1254", "latin-1"):
            try:
                with open(lrc_file, "r", encoding=enc) as f:
                    content = f.read()
                break
            except UnicodeDecodeError:
                continue
            except Exception:
                break
        if content:
            return _parse_lrc_text(content)

    # Gömülü söz kontrolü (USLT / ©lyr / LYRICS)
    if p.exists():
        try:
            import mutagen
            mf = mutagen.File(str(p))
            tags = getattr(mf, "tags", None) or {}
            for k in list(tags.keys()):
                kl = k.lower()
                if kl.startswith("uslt") or kl in ("\xa9lyr", "lyrics", "unsyncedlyrics"):
                    val = tags[k]
                    txt = getattr(val, "text", None) or (val[0] if isinstance(val, list) and val else str(val))
                    txt = _fix_legacy_encoding(str(txt))
                    if txt:
                        return _parse_lrc_text(txt)
        except Exception:
            pass

    return False, []


def crop_to_square(pixmap: QPixmap, target_size: int = 120, trim_border_percent: float = 0.0) -> QPixmap:
    """
    Herhangi bir kapağı 1:1 kare olacak şekilde ortadan kırpar (center crop).
    Kenarlardaki siyah bant veya site logoları için trim_border_percent (%3-5) kırpabilir.
    """
    if pixmap.isNull():
        return pixmap

    w = pixmap.width()
    h = pixmap.height()

    if trim_border_percent > 0:
        inset_x = int(w * trim_border_percent)
        inset_y = int(h * trim_border_percent)
        pixmap = pixmap.copy(inset_x, inset_y, w - 2 * inset_x, h - 2 * inset_y)
        w = pixmap.width()
        h = pixmap.height()

    side = min(w, h)
    ox = (w - side) // 2
    oy = (h - side) // 2
    square = pixmap.copy(ox, oy, side, side)
    return square.scaled(target_size, target_size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


_FALLBACK_CACHE: Dict[str, QPixmap] = {}

def get_fallback_cover_pixmap(title: str = "", artist: str = "", size: int = 120) -> QPixmap:
    """
    Kapak resmi yoksa eski kahverengi vinil yerine; şarkı adından türetilmiş
    yumuşak, doygunluğu düşük modern koyu gradyan ve ortada sanatçı/başlığın baş harfi.
    """
    cache_key = f"{title}_{artist}_{size}"
    if cache_key in _FALLBACK_CACHE:
        return _FALLBACK_CACHE[cache_key]

    raw_text = (title or artist or "P").strip()
    h_val = int(hashlib.md5(f"{title}_{artist}".encode("utf-8")).hexdigest()[:6], 16)
    hue = (h_val % 360)

    # Koyu zemin paletine uyumlu: düşük doygunluk, koyu parlaklık
    c1 = QColor.fromHsv(hue, 95, 38)
    c2 = QColor.fromHsv((hue + 35) % 360, 110, 20)

    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)

    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, c1)
    grad.setColorAt(1.0, c2)

    radius = max(4.0, size * 0.12)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(grad))
    painter.drawRoundedRect(QRectF(0, 0, size, size), radius, radius)

    # Hafif minimal doku
    painter.setPen(QPen(QColor(255, 255, 255, 14), 1.2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(size * 0.8, size * 0.2), size * 0.4, size * 0.4)

    # Baş harf
    initial = raw_text[0].upper() if raw_text else "P"
    font_size = int(size * 0.42)
    font = QFont("Segoe UI", font_size, QFont.Weight.Bold)
    painter.setFont(font)
    painter.setPen(QColor(255, 255, 255, 190))
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, initial)

    painter.end()

    pix = QPixmap.fromImage(img)
    _FALLBACK_CACHE[cache_key] = pix
    return pix


def fetch_itunes_cover(title: str, artist: str, covers_dir: Path) -> Optional[str]:
    """
    Kapak yokken iTunes Search API üzerinden limit=5 ile arama yapar,
    başlık/sanatçı benzerliğini (SequenceMatcher >= 0.58) doğrular ve bulunamayanlar için
    30 günlük negatif önbellek işaretçisi yazar.
    """
    import time
    import json
    import difflib
    import urllib.request
    import urllib.parse

    q = f"{title} {artist}".strip()
    if not q:
        return None

    hash_key = hashlib.md5(_tr_lower_str(q).encode("utf-8")).hexdigest()
    out_file = covers_dir / f"itunes_{hash_key}.jpg"
    if out_file.exists():
        return str(out_file)

    neg_marker = covers_dir / f"itunes_none_{hash_key}"
    if neg_marker.exists():
        try:
            if (time.time() - neg_marker.stat().st_mtime) < (30 * 86400):
                return None
        except Exception:
            pass

    def _norm_cmp(s: str) -> str:
        s = _tr_lower_str(s or "")
        return re.sub(r"[^a-z0-9çğıöşü]+", " ", s).strip()

    want_t = _norm_cmp(title)
    want_a = _norm_cmp(artist)

    try:
        url = f"https://itunes.apple.com/search?term={urllib.parse.quote(q)}&entity=song&limit=5"
        req = urllib.request.Request(url, headers={"User-Agent": "PikapMusicPlayer/2.0"})
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            for item in data.get("results", []):
                got_t = _norm_cmp(item.get("trackName", ""))
                got_a = _norm_cmp(item.get("artistName", ""))
                t_sim = difflib.SequenceMatcher(None, want_t, got_t).ratio() if want_t else 0.7
                if want_t and got_t and (want_t in got_t or got_t in want_t):
                    t_sim = max(t_sim, 0.80)
                if want_a:
                    a_sim = difflib.SequenceMatcher(None, want_a, got_a).ratio()
                    if want_a in got_a or got_a in want_a:
                        a_sim = max(a_sim, 0.82)
                    ok = (t_sim >= 0.58 and a_sim >= 0.52) or ((t_sim + a_sim) * 0.5 >= 0.62)
                else:
                    ok = t_sim >= 0.62

                if not ok:
                    continue

                art_url = item.get("artworkUrl100", "")
                if art_url:
                    hq_url = art_url.replace("100x100bb", "600x600bb")
                    dl_req = urllib.request.Request(hq_url, headers={"User-Agent": "PikapMusicPlayer/2.0"})
                    with urllib.request.urlopen(dl_req, timeout=5.0) as dl_resp:
                        with open(out_file, "wb") as f:
                            f.write(dl_resp.read())
                    return str(out_file)
        # Ağ başarılı ama uygun eşleşme yoksa 30 gün negatif önbelleğe al
        try:
            neg_marker.write_text("none", encoding="utf-8")
        except Exception:
            pass
    except Exception:
        pass

    return None



# =============================================================================
# OTOMATİK METADATA DÜZELTİCİ
# =============================================================================

def _looks_like_garbage_title(title: str, filename: str) -> bool:
    """Başlığın bozuk/eksik/kirli olup olmadığını kontrol eder."""
    if not title or len(title) < 2:
        return True
    garbage_keywords = [
        "mp3.pm", "y2mate", "tubidy", "tamindir", "savefrom",
        "www.", ".com", ".net", "320kbps", "128kbps", "flac",
        "youtube", "soundcloud", "spotify",
    ]
    title_lower = title.lower()
    for kw in garbage_keywords:
        if kw in title_lower:
            return True
    # Çok fazla alt çizgi var mı?
    if title.count("_") > 2:
        return True
    # Başlık dosya adına çok benziyorsa (temizlenmemiş) bozuktur
    stem = Path(filename).stem.lower().replace("_", " ")
    if stem.strip() == title.lower().strip():
        return True
    return False


def fetch_itunes_metadata(title: str, artist: str) -> Optional[Dict[str, Any]]:
    """
    iTunes Search API'den en iyi eşleşen şarkı bilgilerini çeker.
    {'title', 'artist', 'album', 'artwork_url'} döndürür.
    """
    import urllib.request
    import urllib.parse
    import json

    q = f"{title} {artist}".strip()
    if not q:
        return None

    try:
        url = f"https://itunes.apple.com/search?term={urllib.parse.quote(q)}&entity=song&limit=3"
        req = urllib.request.Request(url, headers={"User-Agent": "PikapMusicPlayer/2.0"})
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("resultCount", 0) > 0:
                r = data["results"][0]
                art_url = r.get("artworkUrl100", "").replace("100x100bb", "1400x1400bb")
                return {
                    "title": r.get("trackName", title),
                    "artist": r.get("artistName", artist),
                    "album": r.get("collectionName", ""),
                    "artwork_url": art_url,
                }
    except Exception:
        pass
    return None


def fetch_musicbrainz_metadata(title: str, artist: str) -> Optional[Dict[str, Any]]:
    """
    MusicBrainz API'den metadata çeker (iTunes başarısız olduğunda fallback).
    """
    import urllib.request
    import urllib.parse
    import json

    q = f"recording:{urllib.parse.quote(title)}"
    if artist:
        q += f" AND artist:{urllib.parse.quote(artist)}"

    try:
        url = f"https://musicbrainz.org/ws/2/recording/?query={q}&fmt=json&limit=1"
        headers = {
            "User-Agent": "PikapMusicPlayer/2.0 ( pikap@example.com )",
        }
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            recordings = data.get("recordings", [])
            if recordings:
                rec = recordings[0]
                mb_title = rec.get("title", title)
                mb_artist = ""
                credits = rec.get("artist-credit", [])
                if credits:
                    mb_artist = credits[0].get("artist", {}).get("name", artist)
                mb_album = ""
                releases = rec.get("releases", [])
                if releases:
                    mb_album = releases[0].get("title", "")
                return {
                    "title": mb_title,
                    "artist": mb_artist,
                    "album": mb_album,
                    "artwork_url": "",
                }
    except Exception:
        pass
    return None


def read_raw_cover_bytes(file_path: str) -> Optional[bytes]:
    """Dosyaya gömülü kapak görselinin ham baytlarını döndürür (Geri Al için)."""
    try:
        import mutagen
        p = Path(file_path)
        if not p.exists():
            return None
        audio = mutagen.File(str(p))
        if audio is None:
            return None
        ext = p.suffix.lower()
        if ext == ".mp3" and hasattr(audio, "tags") and audio.tags:
            for k in audio.tags.keys():
                if str(k).startswith("APIC"):
                    return bytes(audio.tags[k].data)
        elif ext in (".m4a", ".aac", ".mp4") and audio.tags and "covr" in audio.tags:
            covr = audio.tags["covr"]
            if covr:
                return bytes(covr[0])
        elif ext == ".flac" and hasattr(audio, "pictures") and audio.pictures:
            return bytes(audio.pictures[0].data)
    except Exception:
        pass
    return None


def write_full_metadata_to_file(
    file_path: str,
    title: str,
    artist: str,
    album: str,
    album_artist: str = "",
    year: str = "",
    genre: str = "",
    track_number: int = 0,
    total_tracks: int = 0,
    disc_number: int = 0,
    total_discs: int = 0,
    cover_data: Optional[bytes] = None,
    clear_cover: bool = False,
) -> Tuple[bool, str]:
    """
    Mutagen ile ID3/MP4/FLAC/Ogg/Opus etiketlerini ve gömülü kapağı UTF-8/UTF-16 uyumlu yazar.
    Dönüş: (başarılı_mı, hata_nedeni) -> hata_nedeni 'missing', 'readonly', 'locked' veya '' olabilir.
    """
    p = Path(file_path)
    if not p.exists():
        return False, "missing"
    try:
        import os
        if not os.access(str(p), os.W_OK):
            return False, "readonly"
    except Exception:
        pass

    try:
        import base64
        import mutagen
        from mutagen.id3 import (
            ID3, TIT2, TPE1, TALB, TPE2, TDRC, TCON, TRCK, TPOS, APIC, ID3NoHeaderError
        )
        from mutagen.mp4 import MP4, MP4Cover
        from mutagen.flac import FLAC, Picture

        ext = p.suffix.lower()
        if ext == ".mp3":
            try:
                tags = ID3(str(p))
            except ID3NoHeaderError:
                tags = ID3()
            tags["TIT2"] = TIT2(encoding=3, text=title)
            tags["TPE1"] = TPE1(encoding=3, text=artist)
            tags["TALB"] = TALB(encoding=3, text=album)
            if album_artist:
                tags["TPE2"] = TPE2(encoding=3, text=album_artist)
            if year:
                tags["TDRC"] = TDRC(encoding=3, text=str(year))
            if genre:
                tags["TCON"] = TCON(encoding=3, text=genre)
            if track_number > 0:
                trck = f"{track_number}/{total_tracks}" if total_tracks > 0 else str(track_number)
                tags["TRCK"] = TRCK(encoding=3, text=trck)
            if disc_number > 0:
                tpos = f"{disc_number}/{total_discs}" if total_discs > 0 else str(disc_number)
                tags["TPOS"] = TPOS(encoding=3, text=tpos)
            if clear_cover:
                for k in list(tags.keys()):
                    if str(k).startswith("APIC"):
                        del tags[k]
            elif cover_data:
                for k in list(tags.keys()):
                    if str(k).startswith("APIC"):
                        del tags[k]
                tags["APIC"] = APIC(
                    encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover_data
                )
            tags.save(str(p), v2_version=3)
            return True, ""

        elif ext in (".m4a", ".aac", ".mp4"):
            tags = MP4(str(p))
            if tags.tags is None:
                tags.add_tags()
            tags.tags["\xa9nam"] = [title]
            tags.tags["\xa9ART"] = [artist]
            tags.tags["\xa9alb"] = [album]
            if album_artist:
                tags.tags["aART"] = [album_artist]
            if year:
                tags.tags["\xa9day"] = [str(year)]
            if genre:
                tags.tags["\xa9gen"] = [genre]
            if track_number > 0:
                tags.tags["trkn"] = [(track_number, max(0, total_tracks))]
            if disc_number > 0:
                tags.tags["disk"] = [(disc_number, max(0, total_discs))]
            if clear_cover:
                tags.tags.pop("covr", None)
            elif cover_data:
                tags.tags["covr"] = [MP4Cover(cover_data, imageformat=MP4Cover.FORMAT_JPEG)]
            tags.save()
            return True, ""

        elif ext == ".flac":
            tags = FLAC(str(p))
            tags["title"] = [title]
            tags["artist"] = [artist]
            tags["album"] = [album]
            if album_artist:
                tags["albumartist"] = [album_artist]
            if year:
                tags["date"] = [str(year)]
            if genre:
                tags["genre"] = [genre]
            if track_number > 0:
                tags["tracknumber"] = [str(track_number)]
            if total_tracks > 0:
                tags["tracktotal"] = [str(total_tracks)]
            if disc_number > 0:
                tags["discnumber"] = [str(disc_number)]
            if clear_cover:
                tags.clear_pictures()
            elif cover_data:
                tags.clear_pictures()
                pic = Picture()
                pic.type = 3
                pic.mime = "image/jpeg"
                pic.data = cover_data
                tags.add_picture(pic)
            tags.save()
            return True, ""

        elif ext in (".ogg", ".opus"):
            audio = mutagen.File(str(p))
            if audio is None:
                return False, "unsupported"
            audio["title"] = [title]
            audio["artist"] = [artist]
            audio["album"] = [album]
            if album_artist:
                audio["albumartist"] = [album_artist]
            if year:
                audio["date"] = [str(year)]
            if genre:
                audio["genre"] = [genre]
            if track_number > 0:
                audio["tracknumber"] = [str(track_number)]
            if disc_number > 0:
                audio["discnumber"] = [str(disc_number)]
            if clear_cover:
                audio.pop("metadata_block_picture", None)
            elif cover_data:
                pic = Picture()
                pic.type = 3
                pic.mime = "image/jpeg"
                pic.data = cover_data
                audio["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]
            audio.save()
            return True, ""

        return False, "unsupported"
    except PermissionError:
        return False, "readonly"
    except OSError as e:
        return False, "locked" if "used by another process" in str(e).lower() else str(e)
    except Exception as e:
        return False, str(e)


def write_metadata_to_file(file_path: str, title: str, artist: str, album: str,
                            cover_data: Optional[bytes] = None) -> bool:
    """
    Mutagen ile ID3/MP4/FLAC etiketlerini dosyaya yazar.
    """
    try:
        import mutagen
        from mutagen.id3 import ID3, TIT2, TPE1, TALB, APIC, ID3NoHeaderError
        from mutagen.mp4 import MP4, MP4Cover
        from mutagen.flac import FLAC, Picture
        from mutagen.oggvorbis import OggVorbis

        p = Path(file_path)
        ext = p.suffix.lower()

        if ext == ".mp3":
            try:
                tags = ID3(str(p))
            except ID3NoHeaderError:
                tags = ID3()
            tags["TIT2"] = TIT2(encoding=3, text=title)
            tags["TPE1"] = TPE1(encoding=3, text=artist)
            tags["TALB"] = TALB(encoding=3, text=album)
            if cover_data:
                tags["APIC"] = APIC(
                    encoding=3, mime="image/jpeg", type=3,
                    desc="Cover", data=cover_data
                )
            tags.save(str(p), v2_version=3)

        elif ext in (".m4a", ".aac", ".mp4"):
            tags = MP4(str(p))
            if tags.tags is None:
                tags.add_tags()
            tags.tags["\xa9nam"] = [title]
            tags.tags["\xa9ART"] = [artist]
            tags.tags["\xa9alb"] = [album]
            if cover_data:
                tags.tags["covr"] = [MP4Cover(cover_data, imageformat=MP4Cover.FORMAT_JPEG)]
            tags.save()

        elif ext == ".flac":
            tags = FLAC(str(p))
            tags["title"] = [title]
            tags["artist"] = [artist]
            tags["album"] = [album]
            if cover_data:
                pic = Picture()
                pic.type = 3
                pic.mime = "image/jpeg"
                pic.data = cover_data
                tags.add_picture(pic)
            tags.save()

        elif ext in (".ogg", ".opus"):
            tags = OggVorbis(str(p))
            tags["title"] = [title]
            tags["artist"] = [artist]
            tags["album"] = [album]
            tags.save()

        return True
    except Exception as e:
        return False


def fix_track_metadata(
    song: Dict[str, Any],
    covers_dir: Path,
    db=None,
    force: bool = False
) -> Dict[str, Any]:
    """
    Tek bir şarkının metadata'sını kontrol eder, bozuksa düzeltir.
    Güncellenmiş song dict'ini döndürür.
    """
    import urllib.request

    file_path = song.get("file_path", "")
    if not file_path or not os.path.exists(file_path):
        return song

    title = song.get("title", "")
    artist = song.get("artist", "")
    album = song.get("album", "")
    filename = Path(file_path).name

    # Bozuk başlık değilse ve force=False ise atla
    if not force and not _looks_like_garbage_title(title, filename):
        return song

    # 1. iTunes'dan metadata çek
    new_meta = fetch_itunes_metadata(title, artist)

    # 2. iTunes başarısız olursa MusicBrainz'e dön
    if not new_meta or not new_meta.get("title"):
        # Dosya adından temiz başlık çıkar ve tekrar dene
        fb_title, fb_artist, _ = parse_filename_fallback(filename)
        new_meta = fetch_itunes_metadata(fb_title, fb_artist)
        if not new_meta:
            new_meta = fetch_musicbrainz_metadata(fb_title, fb_artist)

    if not new_meta:
        return song  # Düzeltemedik

    new_title = clean_title_string(new_meta.get("title", title)) or title
    new_artist = clean_title_string(new_meta.get("artist", artist)) or artist
    new_album = clean_title_string(new_meta.get("album", album)) or album

    # 3. HD Kapak indir (1400x1400)
    cover_data: Optional[bytes] = None
    new_cover_path: Optional[str] = song.get("cover_path")
    artwork_url = new_meta.get("artwork_url", "")
    if artwork_url:
        try:
            req = urllib.request.Request(
                artwork_url,
                headers={"User-Agent": "PikapMusicPlayer/2.0"}
            )
            with urllib.request.urlopen(req, timeout=8.0) as resp:
                cover_data = resp.read()

            # Kapağı diske kaydet
            hash_key = hashlib.md5(f"{new_title}_{new_artist}".encode()).hexdigest()
            cover_file = covers_dir / f"fixed_{hash_key}.jpg"
            with open(cover_file, "wb") as f:
                f.write(cover_data)
            new_cover_path = str(cover_file)
        except Exception:
            cover_data = None

    # 4. Dosyaya yaz
    write_metadata_to_file(file_path, new_title, new_artist, new_album, cover_data)

    # 5. DB'yi güncelle
    if db is not None:
        song_id = song.get("id")
        if song_id:
            db.update_song_metadata(song_id, new_title, new_artist, new_album, new_cover_path)

    return {
        **song,
        "title": new_title,
        "artist": new_artist,
        "album": new_album,
        "cover_path": new_cover_path or song.get("cover_path"),
    }


def find_and_embed_missing_cover(
    song: Dict[str, Any],
    covers_dir: Path,
    db=None
) -> Optional[str]:
    """
    Kapağı olmayan şarkı için internetten (iTunes) HD kapak çeker,
    fiziksel ses dosyasına gömer ve DB'ye işler.
    """
    cov_path = song.get("cover_path")
    if cov_path and os.path.exists(cov_path):
        return cov_path

    title = song.get("title", "")
    artist = song.get("artist", "")
    file_path = song.get("file_path", "")

    cov = fetch_itunes_cover(title, artist, covers_dir)
    if cov and os.path.exists(cov):
        if file_path and os.path.exists(file_path):
            try:
                with open(cov, "rb") as cf:
                    c_bytes = cf.read()
                write_metadata_to_file(file_path, title, artist, song.get("album", ""), c_bytes)
            except Exception:
                pass
        if db is not None and song.get("id"):
            db.update_song_metadata(song["id"], title, artist, song.get("album", ""), cov)
        return cov
    return None
