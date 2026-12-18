"""
Pikap - Akıllı Çalma Listeleri
Otomatik filtrelenen özel listeler: unutulan parçalar, en yeniler, hiç çalınmayanlar.
"""

from typing import List, Dict, Any
from datetime import datetime, timedelta

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton
)
from PySide6.QtCore import Qt, Signal


SMART_PLAYLISTS = [
    {
        "id": "sp_never_played",
        "name": "Hiç Dinlemediklerim",
        "icon": "clock",
        "desc": "Henüz dinlemediğiniz parçalar",
        "color": "#6366F1",
    },
    {
        "id": "sp_top30days",
        "name": "Son 30 Günde En Çok Dinlenenler",
        "icon": "artist",
        "desc": "Son 30 günün favori parçaları",
        "color": "#FF4D5E",
    },
    {
        "id": "sp_4stars",
        "name": "4 Yıldız Üstü",
        "icon": "heart",
        "desc": "4 ve 5 yıldız verdiğiniz yüksek puanlı şarkılar",
        "color": "#F59E0B",
    },
    {
        "id": "sp_forgotten",
        "name": "Unutulan Cevherler",
        "icon": "clock",
        "desc": "90 günden uzun süredir dinlenmeyenler",
        "color": "#A855F7",
    },
    {
        "id": "sp_recent_added",
        "name": "Son Eklenen 25",
        "icon": "plus",
        "desc": "En son eklenen 25 şarkı",
        "color": "#10B981",
    },
    {
        "id": "sp_favorites",
        "name": "Tüm Favoriler",
        "icon": "heart",
        "desc": "Favorilere eklenen tüm şarkılar",
        "color": "#EC4899",
    },
    {
        "id": "sp_missing",
        "name": "Kayıp Şarkılar",
        "icon": "trash",
        "desc": "Diskten silinmiş veya taşınmış dosyalar",
        "color": "#EF4444",
    },
]


def get_smart_playlist_songs(db, playlist_id: str) -> List[Dict[str, Any]]:
    if playlist_id == "sp_top30days":
        return db.get_top_songs_last_30_days(50)
    if playlist_id == "sp_missing":
        return db.get_missing_songs()

    all_songs = db.get_songs()

    if playlist_id == "sp_never_played":
        return [s for s in all_songs if not s.get("play_count")]

    elif playlist_id == "sp_4stars":
        return [s for s in all_songs if (s.get("rating") or 0) >= 4]

    elif playlist_id == "sp_forgotten":
        cutoff = (datetime.now() - timedelta(days=90)).isoformat()
        result = []
        for s in all_songs:
            lp = s.get("last_played")
            if s.get("play_count", 0) and (not lp or lp < cutoff):
                result.append(s)
        return result

    elif playlist_id == "sp_recent_added":
        sorted_songs = sorted(all_songs, key=lambda x: x.get("date_added", ""), reverse=True)
        return sorted_songs[:25]

    elif playlist_id == "sp_top50":
        sorted_songs = sorted(all_songs, key=lambda x: x.get("play_count", 0) or 0, reverse=True)
        return sorted_songs[:50]

    elif playlist_id == "sp_favorites":
        return [s for s in all_songs if s.get("favorite")]

    return []
