"""
Pikap - Merkezi Tema Durumu ve Renk Paleti (Dark / Light)
Tüm özel QPainter ve inline QSS bileşenlerinin açık/koyu temaya anında uyum sağlaması için tek kaynak.
"""

from PySide6.QtGui import QColor

_CURRENT_THEME: str = "dark"


def set_theme_mode(mode: str):
    global _CURRENT_THEME
    _CURRENT_THEME = "light" if mode == "light" else "dark"


def get_theme_mode() -> str:
    return _CURRENT_THEME


def is_light_mode() -> bool:
    return _CURRENT_THEME == "light"


def colors() -> dict:
    """Aktif temaya göre tutarlı Apple Music / Spotify renk sözlüğü döndürür."""
    if _CURRENT_THEME == "light":
        return {
            "bg": "#F5F5F7",
            "bg_elevated": "#FFFFFF",
            "bg_card": "#FFFFFF",
            "bg_card_hover": "#F0F0F5",
            "bg_input": "#FFFFFF",
            "bg_pill": "#E8E8ED",
            "bg_pill_hover": "#DCDCE4",
            "border": "rgba(0, 0, 0, 0.10)",
            "border_strong": "rgba(0, 0, 0, 0.20)",
            "text": "#1C1C1E",
            "text_secondary": "#636366",
            "text_muted": "#8E8E93",
            "q_card": QColor("#FFFFFF"),
            "q_card_hover": QColor("#EFEFF4"),
            "q_border": QColor(0, 0, 0, 22),
            "q_text": QColor("#1C1C1E"),
            "q_sub": QColor("#636366"),
            "q_muted": QColor("#8E8E93"),
            "q_row_hover": QColor(0, 0, 0, 12),
            "q_row_sel": QColor(0, 0, 0, 20),
        }
    return {
        "bg": "#0E0E10",
        "bg_elevated": "#141416",
        "bg_card": "#1B1B1F",
        "bg_card_hover": "#25252B",
        "bg_input": "#141416",
        "bg_pill": "#1B1B1F",
        "bg_pill_hover": "#282830",
        "border": "rgba(255, 255, 255, 0.10)",
        "border_strong": "rgba(255, 255, 255, 0.24)",
        "text": "#FFFFFF",
        "text_secondary": "#A1A1AA",
        "text_muted": "#71717A",
        "q_card": QColor("#1B1B1F"),
        "q_card_hover": QColor("#26262C"),
        "q_border": QColor(255, 255, 255, 18),
        "q_text": QColor("#FFFFFF"),
        "q_sub": QColor("#A1A1AA"),
        "q_muted": QColor("#71717A"),
        "q_row_hover": QColor(255, 255, 255, 16),
        "q_row_sel": QColor(255, 255, 255, 28),
    }
