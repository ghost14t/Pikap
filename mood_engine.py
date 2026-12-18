"""
Pikap - Ruh Hali Listeleri (Mood Playlists) & Çevrim Dışı Benzer Şarkı Motoru
BPM, enerji, parlaklık, ritmik oynaklık ve tonalite özellik vektörlerine dayalıdır.
"""

import json
import math
from typing import List, Dict, Any, Optional, Tuple


DEFAULT_MOOD_THRESHOLDS: Dict[str, Dict[str, float]] = {
    "calm": {"max_bpm": 105.0, "max_energy": 0.45, "max_brightness": 0.58},
    "focus": {"min_bpm": 70.0, "max_bpm": 122.0, "max_energy": 0.58, "max_rhythm_var": 0.45},
    "energetic": {"min_bpm": 115.0, "min_energy": 0.60},
    "workout": {"min_bpm": 124.0, "min_energy": 0.68, "min_rhythm_var": 0.30},
    "night": {"max_bpm": 112.0, "max_energy": 0.52, "max_brightness": 0.45},
    "happy": {"min_bpm": 102.0, "min_energy": 0.50, "min_brightness": 0.48},
}


MOOD_METADATA = [
    {
        "id": "calm",
        "name_tr": "Sakin",
        "name_en": "Calm",
        "desc_tr": "Düşük tempo ve yumuşak enerji",
        "desc_en": "Low tempo and gentle energy",
        "color": "#38BDF8",
        "icon": "moon",
    },
    {
        "id": "focus",
        "name_tr": "Odak",
        "name_en": "Focus",
        "desc_tr": "Dengeli ritim, çalışma ve okuma için",
        "desc_en": "Steady rhythm for work and study",
        "color": "#818CF8",
        "icon": "disc",
    },
    {
        "id": "energetic",
        "name_tr": "Enerjik",
        "name_en": "Energetic",
        "desc_tr": "Yüksek enerji ve canlı tempo",
        "desc_en": "High energy and upbeat tempo",
        "color": "#F97316",
        "icon": "play",
    },
    {
        "id": "workout",
        "name_tr": "Spor",
        "name_en": "Workout",
        "desc_tr": "Güçlü vuruşlar ve hızlı BPM",
        "desc_en": "Strong beats and fast BPM",
        "color": "#EF4444",
        "icon": "equalizer",
    },
    {
        "id": "night",
        "name_tr": "Gece",
        "name_en": "Night",
        "desc_tr": "Koyu tınılar ve geç saat atmosferi",
        "desc_en": "Warm dark tones for late hours",
        "color": "#A855F7",
        "icon": "moon",
    },
    {
        "id": "happy",
        "name_tr": "Mutlu",
        "name_en": "Happy",
        "desc_tr": "Parlak tınılar ve pozitif ritim",
        "desc_en": "Bright timbre and uplifting groove",
        "color": "#10B981",
        "icon": "heart",
    },
]


def load_mood_thresholds(db) -> Dict[str, Dict[str, float]]:
    raw = db.get_setting("mood_thresholds_json", "")
    merged = {k: dict(v) for k, v in DEFAULT_MOOD_THRESHOLDS.items()}
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    if k in merged and isinstance(v, dict):
                        merged[k].update({rk: float(rv) for rk, rv in v.items()})
        except Exception:
            pass
    return merged


def save_mood_thresholds(db, thresholds: Dict[str, Dict[str, float]]):
    db.set_setting("mood_thresholds_json", json.dumps(thresholds))


def song_matches_mood(analysis: Dict[str, Any], mood_id: str, th: Dict[str, float]) -> bool:
    if not analysis or analysis.get("bpm") is None:
        return False
    bpm = float(analysis.get("bpm") or 120.0)
    energy = float(analysis.get("energy") or 0.5)
    rhythm = float(analysis.get("rhythm_var") or 0.4)
    bright = float(analysis.get("brightness") or 0.5)
    key = str(analysis.get("musical_key") or "")

    if "min_bpm" in th and bpm < th["min_bpm"]:
        return False
    if "max_bpm" in th and bpm > th["max_bpm"]:
        return False
    if "min_energy" in th and energy < th["min_energy"]:
        return False
    if "max_energy" in th and energy > th["max_energy"]:
        return False
    if "min_rhythm_var" in th and rhythm < th["min_rhythm_var"]:
        return False
    if "max_rhythm_var" in th and rhythm > th["max_rhythm_var"]:
        return False
    if "min_brightness" in th and bright < th["min_brightness"]:
        return False
    if "max_brightness" in th and bright > th["max_brightness"]:
        return False

    if mood_id == "happy" and "min" in key and energy < 0.62:
        return False
    return True


def get_mood_songs(db, mood_id: str) -> List[Dict[str, Any]]:
    thresholds = load_mood_thresholds(db)
    th = thresholds.get(mood_id)
    if not th:
        return []
    songs = db.get_songs()
    analyses = db.get_all_song_analyses()
    result = []
    for s in songs:
        a = analyses.get(s["id"])
        if a and song_matches_mood(a, mood_id, th):
            result.append(s)
    return result


def get_all_mood_counts(db) -> Dict[str, int]:
    thresholds = load_mood_thresholds(db)
    songs = db.get_songs()
    analyses = db.get_all_song_analyses()
    counts = {m["id"]: 0 for m in MOOD_METADATA}
    for s in songs:
        a = analyses.get(s["id"])
        if not a:
            continue
        for m in MOOD_METADATA:
            mid = m["id"]
            if song_matches_mood(a, mid, thresholds[mid]):
                counts[mid] += 1
    return counts


_NOTE_TO_SEMITONE = {
    "C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5,
    "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11,
}


def _key_distance(k1: Optional[str], k2: Optional[str]) -> float:
    if not k1 or not k2:
        return 0.2
    if k1 == k2:
        return 0.0
    try:
        n1, m1 = k1.split()
        n2, m2 = k2.split()
        s1 = _NOTE_TO_SEMITONE.get(n1, 0)
        s2 = _NOTE_TO_SEMITONE.get(n2, 0)
        # Göreceli majör/minör veya beşli çember yakınlığı
        if m1 != m2 and ((s1 - s2) % 12 in (3, 9)):
            return 0.08
        diff = (s1 - s2) % 12
        if diff in (5, 7) and m1 == m2:
            return 0.12
        return 0.35
    except Exception:
        return 0.2


def compute_audio_distance(a1: Dict[str, Any], a2: Dict[str, Any]) -> float:
    bpm1 = float(a1.get("bpm") or 120.0) / 180.0
    bpm2 = float(a2.get("bpm") or 120.0) / 180.0
    e1 = float(a1.get("energy") or 0.5)
    e2 = float(a2.get("energy") or 0.5)
    b1 = float(a1.get("brightness") or 0.5)
    b2 = float(a2.get("brightness") or 0.5)
    r1 = float(a1.get("rhythm_var") or 0.4)
    r2 = float(a2.get("rhythm_var") or 0.4)

    vec_d = math.sqrt(
        (bpm1 - bpm2) ** 2 * 1.4
        + (e1 - e2) ** 2 * 1.6
        + (b1 - b2) ** 2 * 1.0
        + (r1 - r2) ** 2 * 0.8
    )
    k_d = _key_distance(a1.get("musical_key"), a2.get("musical_key"))
    return vec_d + k_d


def find_similar_songs(db, target_song_id: int, limit: int = 12) -> List[Dict[str, Any]]:
    """Özellik vektörü mesafesine göre çevrim dışı en benzer şarkıları döndürür."""
    songs = db.get_songs()
    target = next((s for s in songs if s["id"] == target_song_id), None)
    if not target:
        return []

    analyses = db.get_all_song_analyses()
    t_a = analyses.get(target_song_id)
    t_artist = (target.get("artist") or "").strip().lower()
    t_genre = (target.get("genre") or "").strip().lower()

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for s in songs:
        if s["id"] == target_song_id:
            continue
        s_a = analyses.get(s["id"])
        if t_a and t_a.get("bpm") is not None and s_a and s_a.get("bpm") is not None:
            dist = compute_audio_distance(t_a, s_a)
        else:
            dist = 1.5

        if t_artist and (s.get("artist") or "").strip().lower() == t_artist:
            dist -= 0.18
        if t_genre and (s.get("genre") or "").strip().lower() == t_genre:
            dist -= 0.10

        scored.append((dist, s))

    scored.sort(key=lambda x: x[0])
    return [s for _, s in scored[:limit]]
