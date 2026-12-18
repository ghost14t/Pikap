"""
Pikap - Doğal Dil Komutlu Akıllı Arama Ayrıştırıcı (Natural Language Command Search)
Örnek komutlar:
  - "favorilerimi çal", "play my favorites"
  - "90'lar", "80'ler rock", "2000'ler"
  - "sakin rock", "enerjik pop", "gece sürüşü", "sabah enerjisi"
  - "en çok dinlediğim 10 şarkı", "top 20"
  - "son eklenenler", "hiç dinlemediklerim", "karıştır ve çal"
"""

import re
from typing import Dict, Any, List, Optional
from db import tr_lower


def parse_natural_search_command(query: str) -> Optional[Dict[str, Any]]:
    q = tr_lower(query).strip()
    if len(q) < 3:
        return None

    # 1. Favoriler
    if any(kw in q for kw in ("favorilerimi", "favorileri çal", "favori şarkılar", "my favorites", "play favorites")):
        return {"action": "favorites", "label": "Favoriler"}

    # 2. En çok dinlenen N şarkı
    m_top = re.search(r"(?:en\s+[çc]ok\s+dinledi[ğg]im|top)\s*(\d+)?", q)
    if m_top:
        lim = int(m_top.group(1)) if m_top.group(1) else 15
        return {"action": "top_played", "limit": max(1, min(100, lim)), "label": f"En Çok Dinlenen {lim}"}

    # 3. Son eklenenler
    m_rec = re.search(r"(?:son\s+eklenen(?:ler)?|recently\s+added)\s*(\d+)?", q)
    if m_rec:
        lim = int(m_rec.group(1)) if m_rec.group(1) else 20
        return {"action": "recent_added", "limit": max(1, min(100, lim)), "label": "Son Eklenenler"}

    # 4. Hiç dinlenmeyenler
    if any(kw in q for kw in ("hiç dinlemediklerim", "dinlenmeyen", "unplayed", "never played")):
        return {"action": "unplayed", "label": "Hiç Dinlenmeyenler"}

    # 5. Karıştır ve çal
    if any(kw in q for kw in ("karıştır ve çal", "rastgele çal", "shuffle all")):
        return {"action": "shuffle_all", "label": "Karışık Çalma"}

    # 6. On yıllar (80'ler, 90'lar, 2000'ler, 90s)
    m_dec = re.search(r"\b(19)?([5-9]0|20[0-2]0)['’]?(?:l[ae]r|s)\b", q)
    if m_dec:
        raw_y = m_dec.group(0)
        digits = re.search(r"\d{2,4}", raw_y).group(0)
        start_y = int(digits) if len(digits) == 4 else (1900 + int(digits) if int(digits) >= 50 else 2000 + int(digits))
        genre_hint = re.sub(r"\b(19)?([5-9]0|20[0-2]0)['’]?(?:l[ae]r|s)\b", "", q).replace("çal", "").strip()
        return {"action": "decade", "start": start_y, "end": start_y + 9, "genre": genre_hint, "label": f"{start_y}'ler"}

    # 7. Ruh hali + Tür kombinasyonu ("sakin rock", "enerjik pop", "gece", "sabah")
    mood_map = {
        "sakin": "calm", "chill": "calm", "akustik": "calm", "gece": "night",
        "enerjik": "energetic", "hareketli": "energetic", "sabah": "energetic", "spor": "energetic",
        "hüzünlü": "melancholy", "duygusal": "melancholy", "odak": "focus",
    }
    matched_mood = None
    rem_tokens = []
    for tok in q.split():
        if tok in ("çal", "play", "listesi", "müzikler", "şarkılar"):
            continue
        if tok in mood_map and matched_mood is None:
            matched_mood = mood_map[tok]
        else:
            rem_tokens.append(tok)

    if matched_mood is not None:
        return {
            "action": "mood_genre",
            "mood": matched_mood,
            "genre": " ".join(rem_tokens).strip(),
            "label": query.strip(),
        }

    return None


def execute_natural_search(db, query: str) -> Optional[Dict[str, Any]]:
    """Komutu algılarsa {'label': str, 'songs': List[dict]} döndürür; normal arama ise None döner."""
    cmd = parse_natural_search_command(query)
    if not cmd:
        return None

    all_songs = db.get_songs()
    act = cmd["action"]

    if act == "favorites":
        songs = [s for s in all_songs if s.get("favorite")]
    elif act == "top_played":
        songs = sorted([s for s in all_songs if int(s.get("play_count") or 0) > 0], key=lambda x: int(x.get("play_count") or 0), reverse=True)[:cmd["limit"]]
    elif act == "recent_added":
        songs = all_songs[:cmd["limit"]]
    elif act == "unplayed":
        songs = [s for s in all_songs if int(s.get("play_count") or 0) == 0]
    elif act == "shuffle_all":
        import random
        songs = list(all_songs)
        random.shuffle(songs)
    elif act == "decade":
        s_y, e_y = cmd["start"], cmd["end"]
        g_hint = cmd.get("genre", "")
        songs = []
        for s in all_songs:
            try:
                y = int(str(s.get("year") or "")[:4])
            except Exception:
                continue
            if s_y <= y <= e_y:
                if not g_hint or g_hint in tr_lower(s.get("genre") or ""):
                    songs.append(s)
    elif act == "mood_genre":
        g_hint = cmd.get("genre", "")
        from mood_engine import get_mood_songs
        m_songs = get_mood_songs(db, cmd["mood"])
        base = m_songs if m_songs else all_songs
        if g_hint:
            songs = [
                s for s in base
                if g_hint in tr_lower(s.get("genre") or "")
                or g_hint in tr_lower(s.get("title") or "")
                or g_hint in tr_lower(s.get("artist") or "")
            ]
        else:
            songs = base
    else:
        return None

    return {"label": cmd["label"], "songs": songs}
