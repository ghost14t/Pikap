"""
Pikap - Çoklu Dil (i18n) Destek Modülü
Türkçe ve İngilizce dil seçeneklerini yönetir.
"""

from typing import Dict

# Aktif dil ("tr" veya "en")
_CURRENT_LANG = "tr"

STRINGS: Dict[str, Dict[str, str]] = {
    "tr": {
        # Navigasyon / Sidebar
        "nav_home": "Ana Sayfa",
        "nav_songs": "Şarkılar",
        "nav_artists": "Sanatçılar",
        "nav_albums": "Albümler",
        "nav_favorites": "Favoriler",
        "nav_discover": "Keşfet & İndir",
        "nav_wrapped": "Pikap Wrapped",
        "nav_settings": "Ayarlar",
        "section_library": "KİTAPLIK",
        "section_playlists": "ÇALMA LİSTELERİ",
        "btn_add_song": "Şarkı Ekle",
        "btn_new_playlist": "Yeni Liste",
        
        # Üst Çubuk
        "top_settings": "Ayarlar",
        "top_search_placeholder": "Şarkı, sanatçı veya albüm ara…",
        "sort_date_desc": "Eklenme Tarihine Göre",
        "sort_title_asc": "Şarkı Adı (A-Z)",
        "sort_artist_asc": "Sanatçı Adı (A-Z)",
        "sort_plays_desc": "En Çok Dinlenenler",
        
        # Sağ Tık / Eylemler
        "action_play": "Şimdi Çal",
        "action_queue": "Sıradaki Olarak Ekle",
        "action_fav_add": "Favorilere Ekle",
        "action_fav_remove": "Favorilerden Çıkar",
        "action_add_to_playlist": "Çalma Listesine Ekle…",
        "action_edit_tags": "Bilgileri Düzenle (Etiket/Kapak)…",
        "action_move_album": "Başka Albüme Aktar…",
        "action_share_card": "Müzik Paylaşım Kartı Oluştur…",
        "action_delete": "Kitaplıktan Sil…",
        
        # Albüm Detay
        "btn_back": "Geri",
        "btn_play_all": "Tümünü Çal",
        "btn_edit_album": "Albümü Düzenle",
        
        # Ayarlar Diyaloğu
        "settings_title": "Ayarlar",
        "settings_stats_btn": "İstatistikler (Wrapped)",
        "settings_sec_general": "Genel & Görünüm",
        "settings_language": "Uygulama Dili / Language:",
        "settings_theme": "Tema / Görünüm Modu:",
        "theme_dark": "Koyu Grafit (Dark Graphite)",
        "theme_light": "Açık Beyaz (Apple Light Clean)",
        "settings_bg": "Hareketli Arka Plan:",
        "settings_accent": "Vurgu Rengi:",
        "settings_crossfade": "Şarkılar Arası Yumuşak Geçiş (Crossfade):",
        "settings_smart_title": "Akıllı Özellikler:",
        "settings_normalize": "Ses Dengeleme (Loudness Normalization):",
        "settings_gapless": "Boşluksuz Geçiş (Gapless Playback):",
        "settings_smart_autoplay": "Akıllı Autoplay (Benzer Şarkıları Çal):",
        "settings_fix_meta": "Eksik/Bozuk Metadata'yı Düzelt:",
        "settings_save": "Kaydet ve Kapat",
        
        # Dialog Mesajları
        "delete_confirm_title": "Şarkıyı Sil",
        "delete_confirm_single": "Bu şarkıyı kitaplığınızdan silmek istediğinize emin misiniz?",
        "delete_confirm_multi": "Seçilen {count} şarkıyı kitaplığınızdan silmek istediğinize emin misiniz?",
        "move_album_title": "Şarkıyı Başka Albüme Aktar",
        "edit_album_title": "Albümü Düzenle",
        # Yeni özellikler (Kapak Duvarı, Dalga Formu, Analiz, Ruh Halleri, Sağlık)
        "view_list": "Liste",
        "view_cover_wall": "Kapak Duvarı",
        "progress_style_title": "İlerleme çubuğu stili",
        "progress_style_line": "Çizgi",
        "progress_style_waveform": "Dalga formu",
        "section_moods": "RUH HALLERİ",
        "nav_health": "Kitaplık Sağlığı",
        "play_similar": "Benzerlerini Çal",
        "similar_label": "Benzer",
        "analysis_title": "Şarkı analizi",
        "analysis_enable": "Arka plan şarkı analizi (BPM, ruh hali, dalga formu)",
        "analysis_idle_only": "Sadece boştayken analiz et",
        "analysis_cpu_priority": "Analiz CPU önceliği",
        "home_year_ago": "Geçen yıl bu zamanlar",
        "home_forgotten": "Unuttukların",
        "play_all": "Hepsini çal",
        # Ayrıntıları Düzenle (Spotify Tarzı)
        "edit_details_title": "Ayrıntıları düzenle",
        "choose_photo": "Fotoğraf seç",
        "choose_photo_dots": "Fotoğraf seç…",
        "remove_photo": "Fotoğrafı kaldır",
        "revert_original": "Orijinale döndür",
        "low_res_warning": "Düşük çözünürlük (<512 px)",
        "crop_title": "Kapağı kırp",
        "apply": "Uygula",
        "cancel": "Vazgeç",
        "reset_changes": "Değişiklikleri sıfırla",
        "save": "Kaydet",
        "undo": "Geri al",
        "discard_title": "Kaydedilmemiş değişiklikler",
        "discard_msg": "Kaydedilmemiş değişiklikler silinsin mi?",
        "playlist_name_label": "Ad",
        "playlist_desc_label": "Açıklama",
        "playlist_desc_placeholder": "Açıklama ekle",
        "album_name_label": "Albüm adı",
        "album_artist_label": "Albüm sanatçısı",
        "year_label": "Yıl",
        "genre_label": "Tür",
        "disc_count_label": "Disk sayısı",
        "track_count_label": "Toplam parça",
        "notes_label": "Açıklama / Not",
        "tracks_section": "Parçalar",
        "col_track_no": "#",
        "col_title": "Başlık",
        "col_artist": "Sanatçı",
        "apply_all_tracks": "Albüm bilgilerini tüm parçalara uygula",
        "write_tags_files": "Etiketleri dosyalara da yaz",
        "album_updated": "Albüm güncellendi",
        "playlist_updated": "Çalma listesi güncellendi",
        "saving_progress": "Etiketler kaydediliyor ({done}/{total})…",
        "files_failed_summary": "{count} dosya yazılamadı",
        "missing_files_summary": "{count} dosya diskte bulunamadı",
        "merge_album_title": "Albümleri Birleştir",
        "merge_album_msg": "'{name}' adlı bir albüm zaten var. Bu albümle birleştirilsin mi?",
        "name_required": "Ad alanı boş bırakılamaz.",
        "year_invalid": "Yıl 1900 ile {max_year} arasında 4 haneli olmalıdır.",
        "playlist_name_exists": "Bu adda bir çalma listesi zaten var.",
    },
    "en": {
        # Navigation / Sidebar
        "nav_home": "Home",
        "nav_songs": "Songs",
        "nav_artists": "Artists",
        "nav_albums": "Albums",
        "nav_favorites": "Favorites",
        "nav_discover": "Discover & Download",
        "nav_wrapped": "Pikap Wrapped",
        "nav_settings": "Settings",
        "section_library": "LIBRARY",
        "section_playlists": "PLAYLISTS",
        "btn_add_song": "Add Song",
        "btn_new_playlist": "New Playlist",
        
        # Top Header
        "top_settings": "Settings",
        "top_search_placeholder": "Search songs, artists, or albums…",
        "sort_date_desc": "Date Added",
        "sort_title_asc": "Title (A-Z)",
        "sort_artist_asc": "Artist (A-Z)",
        "sort_plays_desc": "Most Played",
        
        # Context Menu / Actions
        "action_play": "Play Now",
        "action_queue": "Play Next in Queue",
        "action_fav_add": "Add to Favorites",
        "action_fav_remove": "Remove from Favorites",
        "action_add_to_playlist": "Add to Playlist…",
        "action_edit_tags": "Edit Info (Tags/Artwork)…",
        "action_move_album": "Move to Another Album…",
        "action_share_card": "Create Music Story Card…",
        "action_delete": "Delete from Library…",
        
        # Album Detail
        "btn_back": "Back",
        "btn_play_all": "Play All",
        "btn_edit_album": "Edit Album",
        
        # Settings Dialog
        "settings_title": "Settings",
        "settings_stats_btn": "Statistics (Wrapped)",
        "settings_sec_general": "General & Appearance",
        "settings_language": "Language / Dil:",
        "settings_theme": "Theme / Appearance Mode:",
        "theme_dark": "Dark Graphite (Default)",
        "theme_light": "Light Clean (Apple White)",
        "settings_bg": "Animated Dynamic Background:",
        "settings_accent": "Accent Color:",
        "settings_crossfade": "Crossfade Songs:",
        "settings_smart_title": "Smart Audio Features:",
        "settings_normalize": "Loudness Normalization:",
        "settings_gapless": "Gapless Playback:",
        "settings_smart_autoplay": "Smart Autoplay (Similar Tracks):",
        "settings_fix_meta": "Auto-Fix Missing/Broken Metadata:",
        "settings_save": "Save and Close",
        
        # Dialog Messages
        "delete_confirm_title": "Delete Song",
        "delete_confirm_single": "Are you sure you want to delete this song from your library?",
        "delete_confirm_multi": "Are you sure you want to delete {count} selected songs from your library?",
        "move_album_title": "Move Song to Another Album",
        "edit_album_title": "Edit Album Info",
        # New features (Cover Wall, Waveform, Analysis, Moods, Health)
        "view_list": "List",
        "view_cover_wall": "Cover Wall",
        "progress_style_title": "Progress bar style",
        "progress_style_line": "Line",
        "progress_style_waveform": "Waveform",
        "section_moods": "MOODS",
        "nav_health": "Library Health",
        "play_similar": "Play Similar Songs",
        "similar_label": "Similar",
        "analysis_title": "Song analysis",
        "analysis_enable": "Background song analysis (BPM, mood, waveform)",
        "analysis_idle_only": "Analyze only when idle",
        "analysis_cpu_priority": "Analysis CPU priority",
        "home_year_ago": "On This Day Last Year",
        "home_forgotten": "Forgotten Favorites",
        "play_all": "Play All",
        # Edit Details (Spotify Style)
        "edit_details_title": "Edit details",
        "choose_photo": "Choose photo",
        "choose_photo_dots": "Choose photo…",
        "remove_photo": "Remove photo",
        "revert_original": "Revert to original",
        "low_res_warning": "Low resolution (<512 px)",
        "crop_title": "Crop cover",
        "apply": "Apply",
        "cancel": "Cancel",
        "reset_changes": "Reset changes",
        "save": "Save",
        "undo": "Undo",
        "discard_title": "Unsaved changes",
        "discard_msg": "Discard unsaved changes?",
        "playlist_name_label": "Name",
        "playlist_desc_label": "Description",
        "playlist_desc_placeholder": "Add an optional description",
        "album_name_label": "Album name",
        "album_artist_label": "Album artist",
        "year_label": "Year",
        "genre_label": "Genre",
        "disc_count_label": "Disc count",
        "track_count_label": "Total tracks",
        "notes_label": "Description / Notes",
        "tracks_section": "Tracks",
        "col_track_no": "#",
        "col_title": "Title",
        "col_artist": "Artist",
        "apply_all_tracks": "Apply album info to all tracks",
        "write_tags_files": "Write tags to files as well",
        "album_updated": "Album updated",
        "playlist_updated": "Playlist updated",
        "saving_progress": "Saving tags ({done}/{total})…",
        "files_failed_summary": "{count} file(s) could not be written",
        "missing_files_summary": "{count} file(s) not found on disk",
        "merge_album_title": "Merge Albums",
        "merge_album_msg": "An album named '{name}' already exists. Merge with it?",
        "name_required": "Name cannot be empty.",
        "year_invalid": "Year must be 4 digits between 1900 and {max_year}.",
        "playlist_name_exists": "A playlist with this name already exists.",
    }
}


def set_language(lang: str):
    """Aktif dili ayarlar ('tr' veya 'en')."""
    global _CURRENT_LANG
    if lang in ("tr", "en"):
        _CURRENT_LANG = lang


def get_language() -> str:
    """Mevcut aktif dili döndürür."""
    return _CURRENT_LANG


def t(key: str, default: str = "", **kwargs) -> str:
    """Çevrilmiş metni döndürür."""
    lang_dict = STRINGS.get(_CURRENT_LANG, STRINGS["tr"])
    val = lang_dict.get(key, STRINGS["tr"].get(key, default or key))
    if kwargs:
        try:
            return val.format(**kwargs)
        except Exception:
            return val
    return val
