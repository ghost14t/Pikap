"""
Pikap - Modern Sayfa Başlığı ve Arama Çubuğu (Top Header)
Büyük sans-serif başlık, şarkı/süre istatistiği, 40 px tam yuvarlak arama kutusu ve sıralama menüsü.
"""

from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QLineEdit,
    QComboBox, QPushButton
)
from PySide6.QtGui import QIcon
from PySide6.QtCore import Qt, Signal

from ui.icons import IconRenderer


class TopHeaderBar(QWidget):
    """Orta içerik alanının üst başlık ve arama çubuğu."""

    search_changed = Signal(str)
    sort_changed = Signal(str)
    view_mode_changed = Signal(str)
    command_palette_clicked = Signal()
    settings_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("mainHeaderArea")
        self.setFixedHeight(84)
        self._build_ui()

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(28, 16, 28, 12)
        layout.setSpacing(14)

        # 1. Sol: Büyük Sayfa Başlığı ve Alt Bilgi
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_box.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.lbl_title = QLabel("Kitaplık", self)
        self.lbl_title.setObjectName("pageMainTitle")
        title_box.addWidget(self.lbl_title)

        self.lbl_subtitle = QLabel("0 şarkı", self)
        self.lbl_subtitle.setObjectName("pageSubtitle")
        title_box.addWidget(self.lbl_subtitle)

        layout.addLayout(title_box)
        layout.addStretch()

        # 2. Sağ: Hızlı Arama Paleti Butonu (Windows için 'Ctrl K')
        self.btn_cmd = QPushButton(" Ctrl K ", self)
        self.btn_cmd.setToolTip("Hızlı Komut Paleti (Ctrl+K)")
        self.btn_cmd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cmd.setFixedHeight(40)
        self.btn_cmd.setStyleSheet("""
            QPushButton {
                background-color: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 20px;
                color: #A1A1AA;
                font-size: 12px;
                font-weight: 600;
                padding: 0 14px;
            }
            QPushButton:hover {
                background-color: #232328;
                color: #FFFFFF;
                border-color: rgba(255, 255, 255, 0.28);
            }
        """)
        self.btn_cmd.clicked.connect(self.command_palette_clicked.emit)
        layout.addWidget(self.btn_cmd)

        # 3. 40 px Yüksekliğinde Tam Yuvarlak Arama Kutusu
        self.search_input = QLineEdit(self)
        self.search_input.setObjectName("modernSearchBox")
        self.search_input.setPlaceholderText("Şarkı, sanatçı veya albüm ara…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFixedHeight(40)
        self.search_input.setFixedWidth(240)
        self.search_input.setStyleSheet("""
            QLineEdit#modernSearchBox {
                background-color: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 20px;
                color: #FFFFFF;
                font-size: 13px;
                padding-left: 36px;
                padding-right: 12px;
            }
            QLineEdit#modernSearchBox:focus {
                border-color: rgba(255, 255, 255, 0.35);
                background-color: #232328;
            }
        """)
        self.search_input.textChanged.connect(self.search_changed.emit)

        # Sol arama ikonu
        self.search_input.addAction(
            IconRenderer.get_icon("search", 16, "#A1A1AA"),
            QLineEdit.ActionPosition.LeadingPosition
        )
        layout.addWidget(self.search_input)

        # 4. Sıralama Açılır Menüsü
        self.sort_combo = QComboBox(self)
        self.sort_combo.setObjectName("modernSortCombo")
        self.sort_combo.setFixedHeight(40)
        self.sort_combo.addItem("Eklenme Tarihine Göre", "date_desc")
        self.sort_combo.addItem("Şarkı Adı (A-Z)", "title_asc")
        self.sort_combo.addItem("Sanatçı Adı (A-Z)", "artist_asc")
        self.sort_combo.addItem("En Çok Dinlenenler", "play_count_desc")
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        layout.addWidget(self.sort_combo)

        # 5. Görünüm Modu Seçici (Liste vs Kapak Duvarı)
        self.view_container = QWidget(self)
        self.view_container.setFixedHeight(40)
        self.view_container.setStyleSheet("""
            QWidget {
                background-color: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 20px;
            }
        """)
        vc_layout = QHBoxLayout(self.view_container)
        vc_layout.setContentsMargins(3, 3, 3, 3)
        vc_layout.setSpacing(2)

        self.btn_view_list = QPushButton(self.view_container)
        self.btn_view_list.setFixedSize(34, 32)
        self.btn_view_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_view_list.setIcon(IconRenderer.get_icon("queue", 16, "#FFFFFF"))
        self.btn_view_list.setToolTip("Liste")
        self.btn_view_list.setStyleSheet("background: rgba(255, 255, 255, 0.14); border: none; border-radius: 16px;")
        self.btn_view_list.clicked.connect(lambda: self._set_view_mode("list"))
        vc_layout.addWidget(self.btn_view_list)

        self.btn_view_grid = QPushButton(self.view_container)
        self.btn_view_grid.setFixedSize(34, 32)
        self.btn_view_grid.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_view_grid.setIcon(IconRenderer.get_icon("album", 16, "#A1A1AA"))
        self.btn_view_grid.setToolTip("Kapak Duvarı")
        self.btn_view_grid.setStyleSheet("background: transparent; border: none; border-radius: 16px;")
        self.btn_view_grid.clicked.connect(lambda: self._set_view_mode("grid"))
        vc_layout.addWidget(self.btn_view_grid)

        self.view_container.setVisible(False)
        layout.addWidget(self.view_container)

        # 6. Ayarlar Butonu (Görselde istenen sağ üst bar ayarlar butonu)
        self.btn_settings = QPushButton(self)
        self.btn_settings.setObjectName("topHeaderSettingsBtn")
        self.btn_settings.setToolTip("Ayarlar (Görünüm, Dil, Ses)")
        self.btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings.setFixedHeight(40)
        self.btn_settings.setIcon(IconRenderer.get_icon("settings", 17, "#FFFFFF"))
        self.btn_settings.setText("  Ayarlar")
        self.btn_settings.setStyleSheet("""
            QPushButton#topHeaderSettingsBtn {
                background-color: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 20px;
                color: #FFFFFF;
                font-size: 12.5px;
                font-weight: 600;
                padding: 0 16px 0 14px;
            }
            QPushButton#topHeaderSettingsBtn:hover {
                background-color: #26262C;
                border-color: rgba(255, 255, 255, 0.28);
                color: #FFFFFF;
            }
        """)
        self.btn_settings.clicked.connect(self.settings_clicked.emit)
        layout.addWidget(self.btn_settings)
        self._theme_mode = "dark"
        self._view_mode = "list"
        self.set_theme_mode("dark")

    def set_theme_mode(self, theme: str):
        is_light = (theme == "light")
        self._theme_mode = "light" if is_light else "dark"
        bg = "#FFFFFF" if is_light else "#1B1B1F"
        bg_hover = "#EFEFF4" if is_light else "#26262C"
        bg_focus = "#FFFFFF" if is_light else "#232328"
        border = "rgba(0, 0, 0, 0.10)" if is_light else "rgba(255, 255, 255, 0.12)"
        border_hover = "rgba(0, 0, 0, 0.22)" if is_light else "rgba(255, 255, 255, 0.28)"
        txt = "#1C1C1E" if is_light else "#FFFFFF"
        muted = "#636366" if is_light else "#A1A1AA"

        self.btn_cmd.setStyleSheet(f"""
            QPushButton {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 20px;
                color: {muted};
                font-size: 12px;
                font-weight: 600;
                padding: 0 14px;
            }}
            QPushButton:hover {{
                background-color: {bg_hover};
                color: {txt};
                border-color: {border_hover};
            }}
        """)
        self.search_input.setStyleSheet(f"""
            QLineEdit#modernSearchBox {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 20px;
                color: {txt};
                font-size: 13px;
                padding-left: 36px;
                padding-right: 12px;
            }}
            QLineEdit#modernSearchBox:focus {{
                border-color: {border_hover};
                background-color: {bg_focus};
            }}
        """)
        self.view_container.setStyleSheet(f"""
            QWidget {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 20px;
            }}
        """)
        self.btn_settings.setIcon(IconRenderer.get_icon("settings", 17, txt))
        self.btn_settings.setStyleSheet(f"""
            QPushButton#topHeaderSettingsBtn {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 20px;
                color: {txt};
                font-size: 12.5px;
                font-weight: 600;
                padding: 0 16px 0 14px;
            }}
            QPushButton#topHeaderSettingsBtn:hover {{
                background-color: {bg_hover};
                border-color: {border_hover};
                color: {txt};
            }}
        """)
        popup_bg = "#FFFFFF" if is_light else "#1E1E22"
        popup_sel = "rgba(0, 0, 0, 0.07)" if is_light else "#2A2A30"
        self.sort_combo.setStyleSheet(f"""
            QComboBox#modernSortCombo {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 20px;
                color: {txt if is_light else '#D4D4D8'};
                font-size: 12px;
                font-weight: 600;
                padding: 0 30px 0 16px;
            }}
            QComboBox#modernSortCombo:hover {{
                background-color: {bg_hover};
                border-color: {border_hover};
                color: {txt};
            }}
            QComboBox#modernSortCombo::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: center right;
                width: 26px;
                border: none;
                background: transparent;
            }}
            QComboBox#modernSortCombo::down-arrow {{
                image: none;
                width: 0;
                height: 0;
                border-left: 4px solid transparent;
                border-right: 4px solid transparent;
                border-top: 5px solid {muted};
                margin-right: 10px;
            }}
            QComboBox#modernSortCombo QAbstractItemView {{
                background-color: {popup_bg};
                color: {txt};
                border: 1px solid {border};
                border-radius: 10px;
                selection-background-color: {popup_sel};
                selection-color: {txt};
                padding: 4px;
                outline: none;
            }}
        """)
        self.set_view_mode_state(self._view_mode)

    @property
    def search_box(self) -> QLineEdit:
        return self.search_input

    def set_title(self, title: str, subtitle: str = ""):
        self.lbl_title.setText(title)
        self.lbl_subtitle.setText(subtitle)

    def set_search_visible(self, visible: bool):
        self.search_input.setVisible(visible)
        self.btn_cmd.setVisible(visible)

    def set_sort_visible(self, visible: bool):
        self.sort_combo.setVisible(visible)

    def set_view_mode_visible(self, visible: bool):
        self.view_container.setVisible(visible)

    def set_view_mode_state(self, mode: str):
        self._view_mode = mode
        is_light = (getattr(self, "_theme_mode", "dark") == "light")
        act_bg = "rgba(0, 0, 0, 0.10)" if is_light else "rgba(255, 255, 255, 0.16)"
        act_ic = "#1C1C1E" if is_light else "#FFFFFF"
        inact_ic = "#636366" if is_light else "#A1A1AA"
        if mode == "list":
            self.btn_view_list.setStyleSheet(f"background: {act_bg}; border: none; border-radius: 16px;")
            self.btn_view_list.setIcon(IconRenderer.get_icon("queue", 16, act_ic))
            self.btn_view_grid.setStyleSheet("background: transparent; border: none; border-radius: 16px;")
            self.btn_view_grid.setIcon(IconRenderer.get_icon("album", 16, inact_ic))
        else:
            self.btn_view_grid.setStyleSheet(f"background: {act_bg}; border: none; border-radius: 16px;")
            self.btn_view_grid.setIcon(IconRenderer.get_icon("album", 16, act_ic))
            self.btn_view_list.setStyleSheet("background: transparent; border: none; border-radius: 16px;")
            self.btn_view_list.setIcon(IconRenderer.get_icon("queue", 16, inact_ic))

    def _set_view_mode(self, mode: str):
        self.set_view_mode_state(mode)
        self.view_mode_changed.emit(mode)

    def _on_sort_changed(self, index: int):
        val = self.sort_combo.currentData()
        if val:
            self.sort_changed.emit(val)

    def retranslate_ui(self):
        from i18n import get_language
        is_en = (get_language() == "en")
        self.btn_settings.setText("  Settings" if is_en else "  Ayarlar")
        self.btn_settings.setToolTip("Settings (Appearance, Audio, Language)" if is_en else "Ayarlar (Görünüm, Ses, Dil)")
        self.search_input.setPlaceholderText("Search songs, artists, or albums…" if is_en else "Şarkı, sanatçı veya albüm ara…")

        # Sıralama seçeneklerini güncelle
        curr_idx = self.sort_combo.currentIndex()
        self.sort_combo.blockSignals(True)
        self.sort_combo.clear()
        if is_en:
            self.sort_combo.addItem("Date Added", "date_desc")
            self.sort_combo.addItem("Title (A-Z)", "title_asc")
            self.sort_combo.addItem("Artist (A-Z)", "artist_asc")
            self.sort_combo.addItem("Most Played", "play_count_desc")
        else:
            self.sort_combo.addItem("Eklenme Tarihine Göre", "date_desc")
            self.sort_combo.addItem("Şarkı Adı (A-Z)", "title_asc")
            self.sort_combo.addItem("Sanatçı Adı (A-Z)", "artist_asc")
            self.sort_combo.addItem("En Çok Dinlenenler", "play_count_desc")
        self.sort_combo.setCurrentIndex(curr_idx if curr_idx >= 0 else 0)
        self.sort_combo.blockSignals(False)
