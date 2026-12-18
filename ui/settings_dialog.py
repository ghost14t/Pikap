"""
Pikap - Apple & Spotify Standartlarında Modal Katman Ayarlar Penceresi
%60 karartılmış modal katman, 880x600 px frameless kart, anında otomatik kayıt,
özel AnimatedToggle, SegmentedControl, ThemeSelector ve SMTC entegrasyon ayarları.
"""

import os
import sys
import socket
from pathlib import Path
from typing import Dict, Any, Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QSlider, QPushButton, QFrame, QScrollArea, QStackedWidget,
    QMessageBox, QGraphicsOpacityEffect, QFileDialog, QGridLayout, QSizePolicy
)
from PySide6.QtGui import QColor, QPainter, QBrush, QPen, QFont, QKeyEvent, QMouseEvent
from PySide6.QtCore import Qt, Signal, QTimer, QRectF, QPropertyAnimation, QEasingCurve, QPointF

from ui.icons import IconRenderer
from ui.toggle import AnimatedToggle
from ui.settings_controls import SegmentedControl, ThemeSelectorWidget, AccentColorPickerWidget
from bgs.manager import BG_TYPES
from i18n import t, get_language, set_language


class SettingRow(QFrame):
    """En az 64 px yüksekliğinde, sol başlık/açıklama ve sağ kontrol satırı."""

    def __init__(self, title: str, desc: str, control_widget: QWidget, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(68)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.setStyleSheet("""
            SettingRow {
                background: transparent;
                border: none;
            }
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(16)

        # Sol Metinler (KESİNLİKLE border/background/padding olmadan)
        text_col = QVBoxLayout()
        text_col.setSpacing(4)
        text_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.lbl_title = QLabel(title, self)
        self.lbl_title.setObjectName("settingRowTitle")
        self.lbl_title.setStyleSheet("border: none; background: transparent; padding: 0; color: #F5F5F7; font-size: 14px; font-weight: 600;")
        text_col.addWidget(self.lbl_title)

        if desc:
            self.lbl_desc = QLabel(desc, self)
            self.lbl_desc.setObjectName("settingRowDesc")
            self.lbl_desc.setStyleSheet("border: none; background: transparent; padding: 0; color: #A1A1AA; font-size: 12.5px; font-weight: 400;")
            self.lbl_desc.setWordWrap(True)
            self.lbl_desc.setMinimumWidth(140)
            self.lbl_desc.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
            text_col.addWidget(self.lbl_desc)

        layout.addLayout(text_col, stretch=1)

        # Sağ Kontrol (sağa yaslı)
        layout.addWidget(control_widget, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)


class SettingsCard(QFrame):
    """12 px köşeli, #1B1B1F zeminli, 1 px #FFFFFF0F kenarlıklı ayar kartı."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("""
            SettingsCard {
                background-color: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.06);
                border-radius: 12px;
            }
        """)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 4, 0, 4)
        self.layout.setSpacing(0)

    def add_row(self, title: str, desc: str, control_widget: QWidget, add_divider: bool = True):
        row = SettingRow(title, desc, control_widget, self)
        self.layout.addWidget(row)
        if add_divider:
            divider = QFrame(self)
            divider.setFixedHeight(1)
            divider.setStyleSheet("background-color: rgba(255, 255, 255, 0.05); border: none; margin: 0 16px;")
            self.layout.addWidget(divider)
        return row


class SettingsOverlay(QWidget):
    """
    Ana pencerenin üzerini %60 karartan, 880x600 px boyutunda
    modern frameless modal ayarlar katmanı.
    """

    settings_changed = Signal(dict)
    open_wrapped_clicked = Signal()
    audio_device_changed = Signal(str)
    watched_folders_changed = Signal()
    backup_requested = Signal()
    restore_requested = Signal()
    import_m3u_requested = Signal()
    show_missing_songs_requested = Signal()
    analysis_pause_toggled = Signal(bool)
    open_health_requested = Signal()
    edit_home_layout_requested = Signal()

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self._custom_media_path = self.db.get_setting("bg_custom_path", "")
        self._accent_color = QColor(self.db.get_setting("accent_mode", "#FF4D5E") if self.db.get_setting("accent_mode") != "auto" else "#FF4D5E")

        # Otomatik boyut ve odak
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setVisible(False)

        # 2 sn'lik 'Kaydedildi' bildirimi için zamanlayıcı
        self._save_toast_timer = QTimer(self)
        self._save_toast_timer.setSingleShot(True)
        self._save_toast_timer.setInterval(2000)
        self._save_toast_timer.timeout.connect(self._hide_saved_pill)

        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # 880 x 600 Modal Kart
        self.card = QFrame(self)
        self.card.setFixedSize(880, 600)
        self.card.setStyleSheet("""
            QFrame#settingsModalCard {
                background-color: #141416;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 16px;
            }
        """)
        self.card.setObjectName("settingsModalCard")

        card_layout = QHBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # -------------------------------------------------------------
        # SOL MENÜ (200 px)
        # -------------------------------------------------------------
        sidebar = QFrame(self.card)
        self._sidebar_frame = sidebar
        sidebar.setFixedWidth(200)
        sidebar.setStyleSheet("""
            QFrame {
                background-color: #111113;
                border-top-left-radius: 16px;
                border-bottom-left-radius: 16px;
                border-right: 1px solid rgba(255, 255, 255, 0.06);
            }
        """)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(12, 24, 12, 16)
        side_layout.setSpacing(4)

        # Sol Üst Başlık
        is_en = (get_language() == "en")
        self.lbl_app = QLabel("Settings" if is_en else "Ayarlar", sidebar)
        self.lbl_app.setStyleSheet("color: #FFFFFF; font-size: 18px; font-weight: 800; padding: 4px 10px 14px 10px; border:none; background:transparent;")
        side_layout.addWidget(self.lbl_app)

        self._nav_buttons = []
        nav_items = [
            ("appearance", "Appearance & Theme" if is_en else "Görünüm ve Tema", "album"),
            ("language", "Language & Region" if is_en else "Dil ve Bölge", "search"),
            ("audio", "Audio & Playback" if is_en else "Ses ve Çalma", "play"),
            ("library", "Library" if is_en else "Kitaplık", "library"),
            ("advanced", "Advanced" if is_en else "Gelişmiş", "settings"),
        ]

        for idx, (nid, title, icon_name) in enumerate(nav_items):
            btn = QPushButton(f"  {title}", sidebar)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(40)
            btn.setIcon(IconRenderer.get_icon(icon_name, 16, "#A1A1AA"))
            btn.clicked.connect(lambda _, i=idx: self._switch_tab(i))
            side_layout.addWidget(btn)
            self._nav_buttons.append(btn)

        side_layout.addStretch()

        # İstatistikler (Wrapped) Navigasyon Butonu
        self.btn_stats = QPushButton("  Statistics (Wrapped)" if is_en else "  İstatistikler (Wrapped)", sidebar)
        self.btn_stats.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stats.setFixedHeight(38)
        self.btn_stats.setIcon(IconRenderer.get_icon("heart", 15, "#FF4D5E"))
        self.btn_stats.setStyleSheet("""
            QPushButton {
                background: rgba(255, 77, 94, 0.08);
                color: #FF4D5E;
                border: 1px solid rgba(255, 77, 94, 0.20);
                border-radius: 8px;
                text-align: left;
                padding-left: 10px;
                font-weight: 600;
                font-size: 12px;
            }
            QPushButton:hover {
                background: rgba(255, 77, 94, 0.16);
                color: #FFFFFF;
            }
        """)
        self.btn_stats.clicked.connect(lambda: (self.close_overlay(), self.open_wrapped_clicked.emit()))
        side_layout.addWidget(self.btn_stats)

        card_layout.addWidget(sidebar)

        # -------------------------------------------------------------
        # SAĞ İÇERİK ALANI
        # -------------------------------------------------------------
        right_container = QWidget(self.card)
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(28, 20, 28, 20)
        right_layout.setSpacing(12)

        # Sağ Üst Kapat (X) Butonu
        top_bar = QHBoxLayout()
        top_bar.addStretch()

        self.btn_close = QPushButton(right_container)
        self.btn_close.setFixedSize(30, 30)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setIcon(IconRenderer.get_icon("close", 14, "#A1A1AA"))
        self.btn_close.setStyleSheet("""
            QPushButton {
                background: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 15px;
            }
            QPushButton:hover {
                background: #28282E;
                color: #FFFFFF;
            }
        """)
        self.btn_close.clicked.connect(self.close_overlay)
        top_bar.addWidget(self.btn_close)
        right_layout.addLayout(top_bar)

        # QStackedWidget ile Sekmeler
        self.pages_stack = QStackedWidget(right_container)

        # 1. Görünüm ve Tema
        self.page_appearance = self._create_scrollable_page()
        self._build_page_appearance(self.page_appearance)
        self.pages_stack.addWidget(self.page_appearance)

        # 2. Dil ve Bölge
        self.page_lang = self._create_scrollable_page()
        self._build_page_language(self.page_lang)
        self.pages_stack.addWidget(self.page_lang)

        # 3. Ses ve Çalma
        self.page_audio = self._create_scrollable_page()
        self._build_page_audio(self.page_audio)
        self.pages_stack.addWidget(self.page_audio)

        # 4. Kitaplık
        self.page_lib = self._create_scrollable_page()
        self._build_page_library(self.page_lib)
        self.pages_stack.addWidget(self.page_lib)

        # 5. Gelişmiş
        self.page_adv = self._create_scrollable_page()
        self._build_page_advanced(self.page_adv)
        self.pages_stack.addWidget(self.page_adv)

        right_layout.addWidget(self.pages_stack, stretch=1)

        # Sağ Alt Otomatik Kaydedildi Bildirimi (Pill)
        self.saved_pill = QLabel("✓ Kaydedildi", self.card)
        self.saved_pill.setStyleSheet("""
            background-color: #10B981;
            color: #FFFFFF;
            font-size: 11.5px;
            font-weight: 700;
            padding: 5px 14px;
            border-radius: 12px;
        """)
        self.saved_pill.setVisible(False)

        card_layout.addWidget(right_container, stretch=1)
        root.addWidget(self.card)

        self._switch_tab(0)

    # -------------------------------------------------------------
    # SAYFA 1: GÖRÜNÜM VE TEMA
    # -------------------------------------------------------------
    def _build_page_appearance(self, page_widget):
        layout = page_widget.content_layout
        is_en = (get_language() == "en")
        self._add_page_header(
            layout,
            "Appearance & Theme" if is_en else "Görünüm ve Tema",
            "Customize Pikap's interface theme, colors, and animated effects." if is_en else "Pikap'ın arayüz temasını, renklerini ve hareketli efektlerini belirleyin."
        )

        # Bölüm: TEMA MODU
        self._add_section_title(layout, "THEME MODE" if is_en else "TEMA MODU")
        card_theme = SettingsCard(page_widget)
        
        saved_theme = self.db.get_setting("theme_mode", "dark")
        self.theme_selector = ThemeSelectorWidget(saved_theme, self._accent_color.name(), card_theme)
        self.theme_selector.theme_selected.connect(lambda t: self._auto_save("theme_mode", t))
        card_theme.add_row(
            "Interface Theme" if is_en else "Arayüz Teması",
            "Dark graphite or Apple Music light mode" if is_en else "Koyu grafit veya Apple Music açık mod",
            self.theme_selector, add_divider=False
        )
        layout.addWidget(card_theme)

        # Bölüm: VURGU RENGİ
        self._add_section_title(layout, "ACCENT COLOR" if is_en else "VURGU RENGİ")
        card_accent = SettingsCard(page_widget)
        saved_accent = self.db.get_setting("accent_mode", "auto")
        self.accent_picker = AccentColorPickerWidget(saved_accent, card_accent)
        self.accent_picker.color_changed.connect(lambda c: self._auto_save("accent_mode", c))
        card_accent.add_row(
            "Dynamic Accent Color" if is_en else "Dinamik Vurgu Rengi",
            "Automatically extracted from cover art or choose a custom color" if is_en else "Kapak resminden otomatik üretilir veya özel renk belirlenir",
            self.accent_picker, add_divider=False
        )
        layout.addWidget(card_accent)

        # Bölüm: HAREKETLİ ARKA PLAN
        self._add_section_title(layout, "ANIMATED BACKGROUND" if is_en else "HAREKETLİ ARKA PLAN")
        card_bg = SettingsCard(page_widget)

        bg_en = {
            "off": "Off (Flat Dark)",
            "aurora": "Aurora (Color Wave)",
            "blurred_cover": "Blurred Cover (Slow Zoom)",
            "audio_waves": "Audio Waves (Spectrum)",
            "particles": "Particles (Floating Lights)",
            "stars": "Starry Sky",
            "rain": "Rainy Glass",
            "custom": "Custom GIF / Media",
        }
        self.combo_bg = QComboBox(card_bg)
        self.combo_bg.setFixedWidth(200)
        self.combo_bg.setObjectName("modernSortCombo")
        for key, name in BG_TYPES.items():
            self.combo_bg.addItem(bg_en.get(key, name) if is_en else name, key)
        saved_bg = self.db.get_setting("bg_type", "off")
        idx_bg = self.combo_bg.findData(saved_bg)
        if idx_bg >= 0:
            self.combo_bg.setCurrentIndex(idx_bg)
        self.combo_bg.currentIndexChanged.connect(lambda: self._auto_save("bg_type", self.combo_bg.currentData()))
        card_bg.add_row(
            "Effect Type" if is_en else "Efekt Türü",
            "Aurora, blurred cover, or particle animations" if is_en else "Aurora, bulanık kapak veya partikül animasyonları",
            self.combo_bg, add_divider=True
        )

        # Efekt Yoğunluğu Slider
        curr_int = int(float(self.db.get_setting("bg_intensity", "0.6")) * 100)
        slider_box = QWidget(card_bg)
        s_layout = QHBoxLayout(slider_box)
        s_layout.setContentsMargins(0, 0, 0, 0)
        s_layout.setSpacing(8)

        lbl_int_val = QLabel(f"{curr_int}%" if is_en else f"%{curr_int}", slider_box)
        lbl_int_val.setStyleSheet("color: #FFFFFF; font-weight: 700; min-width: 38px; border:none; background:transparent;")
        
        self.slider_intensity = QSlider(Qt.Orientation.Horizontal, slider_box)
        self.slider_intensity.setFixedWidth(140)
        self.slider_intensity.setRange(10, 100)
        self.slider_intensity.setValue(curr_int)
        self.slider_intensity.valueChanged.connect(lambda v: (lbl_int_val.setText(f"{v}%" if is_en else f"%{v}"), self._auto_save("bg_intensity", str(v / 100.0))))
        
        s_layout.addWidget(self.slider_intensity)
        s_layout.addWidget(lbl_int_val)
        card_bg.add_row(
            "Effect Intensity" if is_en else "Efekt Yoğunluğu",
            "Opacity and contrast of background animation" if is_en else "Arka plan animasyonunun saydamlığı ve kontrastı",
            slider_box, add_divider=False
        )

        layout.addWidget(card_bg)

        # Bölüm: OYNATICI VE ANA SAYFA GÖRÜNÜMÜ
        self._add_section_title(layout, "PLAYER & HOME VIEW" if is_en else "OYNATICI VE ANA SAYFA GÖRÜNÜMÜ")
        card_ui_extra = SettingsCard(page_widget)

        saved_prog = self.db.get_setting("progress_bar_style", "waveform")
        self.seg_progress_style = SegmentedControl(
            [("line", "Line" if is_en else "Çizgi"), ("waveform", "Waveform" if is_en else "Dalga formu")],
            current_key=saved_prog,
            parent=card_ui_extra,
        )
        self.seg_progress_style.selection_changed.connect(lambda m: self._auto_save("progress_bar_style", m))
        card_ui_extra.add_row(
            "Progress bar style" if is_en else "İlerleme çubuğu stili",
            "Flat line or waveform in bottom player and Now Playing" if is_en else "Alt oynatıcı ve Şimdi Çalıyor ekranında düz çizgi veya dalga formu",
            self.seg_progress_style,
            add_divider=True,
        )

        self.toggle_home_year = AnimatedToggle(self.db.get_setting("home_show_year_ago", "1") == "1", self._accent_color.name(), card_ui_extra)
        self.toggle_home_year.toggled.connect(lambda val: self._auto_save("home_show_year_ago", "1" if val else "0"))
        card_ui_extra.add_row(
            "Home: On This Day Last Year" if is_en else "Ana Sayfa: Geçen Yıl Bu Zamanlar",
            "Songs played around this week one year ago" if is_en else "1 yıl önce aynı hafta dinlenen şarkılar şeridi",
            self.toggle_home_year, add_divider=True
        )

        self.toggle_home_forgotten = AnimatedToggle(self.db.get_setting("home_show_forgotten", "1") == "1", self._accent_color.name(), card_ui_extra)
        self.toggle_home_forgotten.toggled.connect(lambda val: self._auto_save("home_show_forgotten", "1" if val else "0"))
        card_ui_extra.add_row(
            "Home: Forgotten Favorites" if is_en else "Ana Sayfa: Unuttukların",
            "Tracks played 5+ times, not played in 90+ days" if is_en else "5+ kez dinlenip 90+ gündür çalınmayan şarkılar",
            self.toggle_home_forgotten, add_divider=True
        )

        self.toggle_fi_auto = AnimatedToggle(self.db.get_setting("fi_auto_show_on_minimize", "0") == "1", self._accent_color.name(), card_ui_extra)
        self.toggle_fi_auto.toggled.connect(lambda val: self._auto_save("fi_auto_show_on_minimize", "1" if val else "0"))
        card_ui_extra.add_row(
            "Auto-show mini player on minimize" if is_en else "Küçültünce mini oynatıcıyı otomatik göster",
            "Open floating mini player when main window is minimized" if is_en else "Pencere simge durumuna küçültülünce yüzen mini oynatıcıyı aç",
            self.toggle_fi_auto, add_divider=True
        )

        btn_home_edit = QPushButton("Customize" if is_en else "Özelleştir", card_ui_extra)
        btn_home_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_home_edit.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.08); color: #FFFFFF; border: 1px solid rgba(255,255,255,0.14); "
            "border-radius: 7px; font-size: 12px; font-weight: 600; padding: 6px 14px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.16); }"
        )
        btn_home_edit.clicked.connect(lambda: (self.close_overlay(), self.edit_home_layout_requested.emit()))
        card_ui_extra.add_row(
            "Home sections & custom names" if is_en else "Ana Sayfa bölümleri ve özel isimler",
            "Show, hide, and rename the 8 Home sections" if is_en else "Ana sayfadaki 8 bölümü tek tek açıp kapatın veya yeniden adlandırın",
            btn_home_edit, add_divider=True
        )

        disp_prof = self.db.get_setting("display_profile", "1080p · 60 Hz · 512px")
        lbl_disp = QLabel(disp_prof, card_ui_extra)
        lbl_disp.setStyleSheet("color: #A1A1AA; font-size: 12px; font-weight: 600; background: transparent;")
        card_ui_extra.add_row(
            "Active display profile" if is_en else "Aktif ekran ve HiDPI profili",
            "Cover decode & animation FPS are auto-tuned to your monitor" if is_en else "Kapak çözünürlüğü ve akıcılık monitörünüze göre otomatik ölçeklenir",
            lbl_disp, add_divider=False
        )

        layout.addWidget(card_ui_extra)
        layout.addStretch()

    # -------------------------------------------------------------
    # SAYFA 2: DİL VE BÖLGE
    # -------------------------------------------------------------
    def _build_page_language(self, page_widget):
        is_en = (get_language() == "en")
        layout = page_widget.content_layout
        self._add_page_header(
            layout,
            "Language & Region" if is_en else "Dil ve Bölge",
            "Set the application language and regional preferences." if is_en else "Uygulamanın dilini ve bölgesel tercihlerini ayarlayın."
        )

        self._add_section_title(layout, "APPLICATION LANGUAGE" if is_en else "UYGULAMA DİLİ")
        card_lang = SettingsCard(page_widget)

        saved_lang = self.db.get_setting("language", "tr")
        self.seg_lang = SegmentedControl([("tr", "Türkçe"), ("en", "English")], current_key=saved_lang, parent=card_lang)
        self.seg_lang.selection_changed.connect(lambda lang: self._auto_save("language", lang))

        card_lang.add_row(
            "Display Language" if is_en else "Görüntüleme Dili",
            "Interface texts, menus, and notifications update immediately" if is_en else "Arayüz metinleri, menüler ve bildirimler anında güncellenir",
            self.seg_lang,
            add_divider=False
        )
        layout.addWidget(card_lang)
        layout.addStretch()

    def retranslate_ui(self):
        """Ayarlar penceresini seçili dile göre canlı günceller."""
        is_en = (get_language() == "en")
        self.lbl_app.setText("Settings" if is_en else "Ayarlar")
        self.btn_stats.setText("  Statistics (Wrapped)" if is_en else "  İstatistikler (Wrapped)")
        self.saved_pill.setText("✓ Saved" if is_en else "✓ Kaydedildi")
        titles = (
            ["Appearance & Theme", "Language & Region", "Audio & Playback", "Library", "Advanced"]
            if is_en
            else ["Görünüm ve Tema", "Dil ve Bölge", "Ses ve Çalma", "Kitaplık", "Gelişmiş"]
        )
        for btn, ttl in zip(self._nav_buttons, titles):
            btn.setText(f"  {ttl}")

        cur_idx = self.pages_stack.currentIndex()
        builders = [
            (self.page_appearance, self._build_page_appearance),
            (self.page_lang, self._build_page_language),
            (self.page_audio, self._build_page_audio),
            (self.page_lib, self._build_page_library),
            (self.page_adv, self._build_page_advanced),
        ]
        for page_w, builder in builders:
            lay = page_w.content_layout
            while lay.count():
                it = lay.takeAt(0)
                w = it.widget()
                if w is not None:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
                elif it.layout() is not None:
                    sub_l = it.layout()
                    while sub_l.count():
                        sit = sub_l.takeAt(0)
                        sw = sit.widget()
                        if sw is not None:
                            sw.hide()
                            sw.setParent(None)
                            sw.deleteLater()
                    sub_l.deleteLater()
            builder(page_w)
        self.pages_stack.setCurrentIndex(cur_idx)
        if getattr(self, "_is_light", False):
            self.set_theme_mode("light")

    # -------------------------------------------------------------
    # SAYFA 3: SES VE ÇALMA (Arka Planda Oynatma + SMTC + Crossfade)
    # -------------------------------------------------------------
    def _build_page_audio(self, page_widget):
        layout = page_widget.content_layout
        is_en = (get_language() == "en")
        self._add_page_header(
            layout,
            "Audio & Playback" if is_en else "Ses ve Çalma",
            "Crossfade, loudness normalization, SMTC, and background playback options." if is_en else "Geçişler, ses seviyesi dengeleme, SMTC ve arka plan oynatma seçenekleri."
        )

        # Bölüm: ARKA PLANDA OYNATMA VE SİSTEM ENTEGRASYONU
        self._add_section_title(layout, "BACKGROUND PLAYBACK & LOCK SCREEN" if is_en else "ARKA PLANDA OYNATMA VE KİLİT EKRANI")
        card_sys = SettingsCard(page_widget)

        # 1. Kapatınca arka planda çalmaya devam et
        self.toggle_bg_play = AnimatedToggle(self.db.get_setting("bg_playback_enabled", "1") == "1", self._accent_color.name(), card_sys)
        self.toggle_bg_play.toggled.connect(lambda val: self._auto_save("bg_playback_enabled", "1" if val else "0"))
        card_sys.add_row(
            "Continue playing in background when closed" if is_en else "Pencereyi kapatınca arka planda çalmaya devam et",
            "Minimizes to system tray on close without interrupting playback" if is_en else "Pencere kapatıldığında sistem tepsisine küçülür, müzik kesilmez",
            self.toggle_bg_play, add_divider=True
        )

        # 2. Müzik çalarken bilgisayarı uyanık tut
        self.toggle_keep_awake = AnimatedToggle(self.db.get_setting("keep_awake_enabled", "0") == "1", self._accent_color.name(), card_sys)
        self.toggle_keep_awake.toggled.connect(lambda val: self._auto_save("keep_awake_enabled", "1" if val else "0"))
        card_sys.add_row(
            "Keep computer awake while playing" if is_en else "Müzik çalarken bilgisayarı uyanık tut",
            "Prevents the PC from going to sleep during playback" if is_en else "Çalma sırasında bilgisayarın uyku moduna geçmesini engeller",
            self.toggle_keep_awake, add_divider=True
        )

        # 3. Windows Medya Paneli (SMTC) ve Kilit Ekranı
        smtc_box = QWidget(card_sys)
        smtc_box_layout = QHBoxLayout(smtc_box)
        smtc_box_layout.setContentsMargins(0, 0, 0, 0)
        smtc_box_layout.setSpacing(8)

        btn_lockscreen = QPushButton("Lock Screen Settings" if is_en else "Kilit Ekranı Ayarları", smtc_box)
        btn_lockscreen.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_lockscreen.setStyleSheet("""
            QPushButton {
                background: #232328; border: 1px solid rgba(255,255,255,0.12);
                border-radius: 6px; color: #FFFFFF; font-size: 11px; padding: 4px 10px;
            }
            QPushButton:hover { background: #2E2E34; }
        """)
        btn_lockscreen.clicked.connect(lambda: os.startfile("ms-settings:lockscreen") if sys.platform == "win32" else None)
        smtc_box_layout.addWidget(btn_lockscreen)

        self.toggle_smtc = AnimatedToggle(self.db.get_setting("smtc_enabled", "1") == "1", self._accent_color.name(), smtc_box)
        self.toggle_smtc.toggled.connect(lambda val: self._auto_save("smtc_enabled", "1" if val else "0"))
        smtc_box_layout.addWidget(self.toggle_smtc)

        card_sys.add_row(
            "Connect to Windows Media Controls (lock screen)" if is_en else "Windows medya paneline bağlan (kilit ekranı kontrolleri)",
            "Shows track title and controls on Win+L lock screen and volume flyout" if is_en else "Win+L kilit ekranında ve ses açma panelinde şarkı adını ve kontrolleri gösterir",
            smtc_box, add_divider=False
        )
        layout.addWidget(card_sys)

        # Bölüm: GEÇİŞLER VE SES
        self._add_section_title(layout, "TRANSITIONS & AUDIO" if is_en else "GEÇİŞLER VE SES")
        card_audio = SettingsCard(page_widget)

        # Crossfade Slider
        curr_cf = int(self.db.get_setting("crossfade", "0"))
        cf_box = QWidget(card_audio)
        cf_layout = QHBoxLayout(cf_box)
        cf_layout.setContentsMargins(0, 0, 0, 0)
        cf_layout.setSpacing(8)

        sec_unit = "s" if is_en else "sn"
        lbl_cf_num = QLabel(f"{curr_cf} {sec_unit}", cf_box)
        lbl_cf_num.setStyleSheet("color: #FFFFFF; font-weight: 700; min-width: 38px; border:none; background:transparent;")

        self.slider_cf = QSlider(Qt.Orientation.Horizontal, cf_box)
        self.slider_cf.setFixedWidth(140)
        self.slider_cf.setRange(0, 12)
        self.slider_cf.setValue(curr_cf)
        self.slider_cf.valueChanged.connect(lambda v: (lbl_cf_num.setText(f"{v} {sec_unit}"), self._auto_save("crossfade", v)))

        cf_layout.addWidget(self.slider_cf)
        cf_layout.addWidget(lbl_cf_num)
        card_audio.add_row(
            "Crossfade" if is_en else "Yumuşak Geçiş (Crossfade)",
            "Smooth transition duration between tracks (0 - 12 s)" if is_en else "Şarkılar arasında boşluksuz yumuşak geçiş süresi (0 - 12 sn)",
            cf_box, add_divider=True
        )

        # Ses Dengeleme (Loudness Normalization)
        self.toggle_norm = AnimatedToggle(self.db.get_setting("normalize_enabled", "0") == "1", self._accent_color.name(), card_audio)
        self.toggle_norm.toggled.connect(lambda val: self._auto_save("normalize_enabled", "1" if val else "0"))
        card_audio.add_row(
            "Loudness Normalization" if is_en else "Ses Dengeleme (Loudness Normalization)",
            "Automatically balances sudden volume differences between songs" if is_en else "Şarkılar arası ani ses seviyesi farklarını otomatik dengeler",
            self.toggle_norm, add_divider=True
        )

        # Canlı Spektrum Görselleştirici (Visualizer)
        self.toggle_visualizer = AnimatedToggle(self.db.get_setting("visualizer_enabled", "1") == "1", self._accent_color.name(), card_audio)
        self.toggle_visualizer.toggled.connect(lambda val: self._auto_save("visualizer_enabled", "1" if val else "0"))
        card_audio.add_row(
            "Live Spectrum Visualizer" if is_en else "Canlı Spektrum Görselleştirici (Visualizer)",
            "Real-time frequency bars in bottom player and Now Playing" if is_en else "Alt barda ve Şimdi Çalıyor ekranında gerçek zamanlı frekans dalgaları",
            self.toggle_visualizer, add_divider=True
        )

        # Boşluksuz Geçiş (Gapless Playback)
        self.toggle_gapless = AnimatedToggle(self.db.get_setting("gapless_enabled", "0") == "1", self._accent_color.name(), card_audio)
        self.toggle_gapless.toggled.connect(lambda val: self._auto_save("gapless_enabled", "1" if val else "0"))
        card_audio.add_row(
            "Gapless Playback" if is_en else "Boşluksuz Geçiş (Gapless Playback)",
            "Zero delay between tracks on live and continuous albums" if is_en else "Konser ve kesintisiz albümlerde parça arası sıfır gecikme",
            self.toggle_gapless, add_divider=True
        )

        # Akıllı Autoplay
        self.toggle_autoplay = AnimatedToggle(self.db.get_setting("smart_autoplay", "1") == "1", self._accent_color.name(), card_audio)
        self.toggle_autoplay.toggled.connect(lambda val: self._auto_save("smart_autoplay", "1" if val else "0"))
        card_audio.add_row(
            "Smart Autoplay (Endless Flow)" if is_en else "Akıllı Autoplay (Sonsuz Akış)",
            "Continues with similar tracks from your library when the playlist ends" if is_en else "Çalma listesi bitince kütüphaneden benzer parçalarla devam eder",
            self.toggle_autoplay, add_divider=True
        )

        # Ses Çıkış Cihazı (Hoparlör / Kulaklık)
        from PySide6.QtWidgets import QComboBox
        from PySide6.QtMultimedia import QMediaDevices
        self.combo_audio_dev = QComboBox(card_audio)
        self.combo_audio_dev.setFixedWidth(220)
        self.combo_audio_dev.setStyleSheet("""
            QComboBox {
                background: #232328; color: #FFFFFF; border: 1px solid rgba(255,255,255,0.12);
                border-radius: 6px; padding: 5px 10px; font-size: 11.5px;
            }
            QComboBox QAbstractItemView {
                background: #1B1B1F; color: #FFFFFF; selection-background-color: #FF4D5E;
            }
        """)
        saved_dev = self.db.get_setting("audio_device_id", "")
        for dev in QMediaDevices.audioOutputs():
            dev_id = bytes(dev.id().toBase64()).decode("ascii")
            self.combo_audio_dev.addItem(dev.description(), dev_id)
            if dev_id == saved_dev:
                self.combo_audio_dev.setCurrentIndex(self.combo_audio_dev.count() - 1)
        self.combo_audio_dev.currentIndexChanged.connect(self._on_audio_dev_selected)
        card_audio.add_row(
            "Audio Output Device" if is_en else "Ses Çıkış Cihazı",
            "Switch between speakers, headphones, or external DAC" if is_en else "Hoparlör, kulaklık veya harici DAC arasında geçiş yapın",
            self.combo_audio_dev, add_divider=False
        )

        layout.addWidget(card_audio)
        layout.addStretch()

    def _on_audio_dev_selected(self, idx: int):
        dev_id = self.combo_audio_dev.itemData(idx)
        if dev_id:
            self.db.set_setting("audio_device_id", dev_id)
            self.audio_device_changed.emit(dev_id)
            self._show_saved_pill()

    # -------------------------------------------------------------
    # SAYFA 4: KİTAPLIK VE METADATA
    # -------------------------------------------------------------
    def _build_page_library(self, page_widget):
        layout = page_widget.content_layout
        is_en = (get_language() == "en")
        self._add_page_header(
            layout,
            "Library" if is_en else "Kitaplık",
            "Manage tags, album covers, and database for your music collection." if is_en else "Müzik koleksiyonunuzun etiketleri, albüm kapakları ve veritabanı yönetimi."
        )

        self._add_section_title(layout, "METADATA & ARTWORK" if is_en else "METADATA VE KAPAKLAR")
        card_meta = SettingsCard(page_widget)

        btn_fix = QPushButton("Fix All" if is_en else "Tümünü Düzelt", card_meta)
        btn_fix.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_fix.setStyleSheet("""
            QPushButton {
                background: #232328; border: 1px solid rgba(255, 77, 94, 0.40);
                border-radius: 6px; color: #FF4D5E; font-size: 11.5px;
                font-weight: 700; padding: 6px 14px;
            }
            QPushButton:hover { background: rgba(255, 77, 94, 0.15); color: #FFFFFF; }
        """)
        btn_fix.clicked.connect(self._run_metadata_fix)
        card_meta.add_row(
            "Auto Missing Metadata & Ultra HD Cover Finder" if is_en else "Otomatik Eksik Metadata ve Ultra HD Kapak Tamamlayıcı",
            "Fixes missing or broken song info using iTunes Search API" if is_en else "iTunes Search API ile bozuk veya eksik şarkı bilgilerini düzeltir",
            btn_fix, add_divider=False
        )
        layout.addWidget(card_meta)

        self.lbl_fix_status = QLabel("", page_widget)
        self.lbl_fix_status.setStyleSheet("color: #10B981; font-size: 12px; font-weight: 600; padding-left: 4px; border:none; background:transparent;")
        layout.addWidget(self.lbl_fix_status)

        # Klasör İzleme
        self._add_section_title(layout, "WATCHED FOLDERS & MISSING FILES" if is_en else "KLASÖR İZLEME VE KAYIP DOSYALAR")
        card_watch = SettingsCard(page_widget)

        watch_box = QWidget(card_watch)
        watch_lay = QHBoxLayout(watch_box)
        watch_lay.setContentsMargins(0, 0, 0, 0)
        watch_lay.setSpacing(6)
        wf_cnt = len(self.db.get_watched_folders())
        self.lbl_watch_count = QLabel(f"{wf_cnt} folder(s)" if is_en else f"{wf_cnt} klasör", watch_box)
        self.lbl_watch_count.setStyleSheet("color: #A1A1AA; font-size: 11.5px; border:none; background:transparent;")
        watch_lay.addWidget(self.lbl_watch_count)

        btn_add_watch = QPushButton("Add Folder…" if is_en else "Klasör Ekle…", watch_box)
        btn_add_watch.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add_watch.setStyleSheet("QPushButton { background: #232328; border: 1px solid rgba(255,255,255,0.12); border-radius: 6px; color: #FFFFFF; font-size: 11.5px; padding: 5px 12px; } QPushButton:hover { background: #2E2E34; }")
        btn_add_watch.clicked.connect(self._add_watched_folder_prompt)
        watch_lay.addWidget(btn_add_watch)

        btn_clr_watch = QPushButton("Clear" if is_en else "Temizle", watch_box)
        btn_clr_watch.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_clr_watch.setStyleSheet("QPushButton { background: transparent; border: 1px solid rgba(255,255,255,0.10); border-radius: 6px; color: #A1A1AA; font-size: 11px; padding: 5px 10px; } QPushButton:hover { color: #FFFFFF; }")
        btn_clr_watch.clicked.connect(self._clear_watched_folders)
        watch_lay.addWidget(btn_clr_watch)
        card_watch.add_row(
            "Auto Folder Watching" if is_en else "Otomatik Klasör İzleme",
            "Songs placed in watched folders are automatically added to your library" if is_en else "Seçilen klasörlere atılan şarkılar kendiliğinden kitaplığa eklenir",
            watch_box, add_divider=True
        )

        btn_missing = QPushButton("Show Missing Songs" if is_en else "Kayıp Şarkıları Göster", card_watch)
        btn_missing.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_missing.setStyleSheet("QPushButton { background: #232328; border: 1px solid rgba(255,255,255,0.12); border-radius: 6px; color: #FFFFFF; font-size: 11.5px; padding: 6px 12px; } QPushButton:hover { background: #2E2E34; }")
        btn_missing.clicked.connect(lambda: (self.close_overlay(), self.show_missing_songs_requested.emit()))
        card_watch.add_row(
            "Missing File Detection" if is_en else "Eksik Dosya Algılama",
            "Find and relink songs deleted or moved on disk" if is_en else "Diskten silinen veya taşınan şarkıları bulup yeniden bağlayın",
            btn_missing, add_divider=False
        )
        layout.addWidget(card_watch)

        # Yedekleme ve M3U
        self._add_section_title(layout, "BACKUP & M3U PLAYLISTS" if is_en else "YEDEKLEME VE M3U ÇALMA LİSTELERİ")
        card_bak = SettingsCard(page_widget)

        bak_box = QWidget(card_bak)
        bak_lay = QHBoxLayout(bak_box)
        bak_lay.setContentsMargins(0, 0, 0, 0)
        bak_lay.setSpacing(6)
        btn_bak = QPushButton("Backup…" if is_en else "Yedek Al…", bak_box)
        btn_bak.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_bak.setStyleSheet("QPushButton { background: #232328; border: 1px solid rgba(255,255,255,0.12); border-radius: 6px; color: #FFFFFF; font-size: 11.5px; padding: 5px 12px; } QPushButton:hover { background: #2E2E34; }")
        btn_bak.clicked.connect(self.backup_requested.emit)
        bak_lay.addWidget(btn_bak)

        btn_rst = QPushButton("Restore…" if is_en else "Geri Yükle…", bak_box)
        btn_rst.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rst.setStyleSheet("QPushButton { background: #232328; border: 1px solid rgba(255,255,255,0.12); border-radius: 6px; color: #FFFFFF; font-size: 11.5px; padding: 5px 12px; } QPushButton:hover { background: #2E2E34; }")
        btn_rst.clicked.connect(self.restore_requested.emit)
        bak_lay.addWidget(btn_rst)
        card_bak.add_row(
            "Full Database & Settings Backup" if is_en else "Tam Veritabanı & Ayar Yedeği",
            "Export/import library, playlists, and settings in a single .pikapbak file" if is_en else "Kitaplık, listeler ve ayarları tek .pikapbak dosyasında dışa/içe aktarın",
            bak_box, add_divider=True
        )

        btn_m3u = QPushButton("Import M3U…" if is_en else "M3U İçe Aktar…", card_bak)
        btn_m3u.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_m3u.setStyleSheet("QPushButton { background: #232328; border: 1px solid rgba(255,255,255,0.12); border-radius: 6px; color: #FFFFFF; font-size: 11.5px; padding: 6px 12px; } QPushButton:hover { background: #2E2E34; }")
        btn_m3u.clicked.connect(self.import_m3u_requested.emit)
        card_bak.add_row(
            "M3U / M3U8 Playlist" if is_en else "M3U / M3U8 Çalma Listesi",
            "Import external playlist files as a Pikap playlist" if is_en else "Harici çalma listesi dosyalarını Pikap listesi olarak içe aktarın",
            btn_m3u, add_divider=False
        )
        layout.addWidget(card_bak)

        # Şarkı Analizi & Ruh Hali Eşikleri
        self._add_section_title(layout, "SONG ANALYSIS & HEALTH" if is_en else "ŞARKI ANALİZİ VE SAĞLIK")
        card_analysis = SettingsCard(page_widget)

        self.toggle_analysis = AnimatedToggle(self.db.get_setting("analysis_enabled", "1") == "1", self._accent_color.name(), card_analysis)
        self.toggle_analysis.toggled.connect(lambda val: self._auto_save("analysis_enabled", "1" if val else "0"))
        card_analysis.add_row(
            "Song analysis" if is_en else "Şarkı analizi",
            "Extracts BPM, key, energy, and waveform in the background at low priority" if is_en else "Arka planda düşük öncelikle BPM, tonalite, enerji ve dalga formu çıkarır",
            self.toggle_analysis, add_divider=True
        )

        prog_box = QWidget(card_analysis)
        prog_lay = QHBoxLayout(prog_box)
        prog_lay.setContentsMargins(0, 0, 0, 0)
        prog_lay.setSpacing(8)
        analyzed_cnt, total_cnt = self.db.get_analysis_counts()
        self.lbl_analysis_prog = QLabel(f"{analyzed_cnt:,} / {total_cnt:,}".replace(",", "."), prog_box)
        self.lbl_analysis_prog.setStyleSheet("color: #FFFFFF; font-weight: 700; font-size: 12px; border: none; background: transparent;")
        prog_lay.addWidget(self.lbl_analysis_prog)

        self._analysis_paused = False
        self.btn_analysis_pause = QPushButton("Pause" if is_en else "Duraklat", prog_box)
        self.btn_analysis_pause.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_analysis_pause.setStyleSheet("QPushButton { background: #232328; border: 1px solid rgba(255,255,255,0.12); border-radius: 6px; color: #FFFFFF; font-size: 11.5px; padding: 5px 12px; } QPushButton:hover { background: #2E2E34; }")
        self.btn_analysis_pause.clicked.connect(self._toggle_analysis_pause_clicked)
        prog_lay.addWidget(self.btn_analysis_pause)
        card_analysis.add_row(
            "Analysis progress" if is_en else "Analiz ilerlemesi",
            "Remaining songs resume where they left off on launch" if is_en else "Kalan şarkılar uygulama açılışında kaldığı yerden devam eder",
            prog_box, add_divider=True
        )

        self.toggle_analysis_idle = AnimatedToggle(self.db.get_setting("analysis_idle_only", "0") == "1", self._accent_color.name(), card_analysis)
        self.toggle_analysis_idle.toggled.connect(lambda val: self._auto_save("analysis_idle_only", "1" if val else "0"))
        card_analysis.add_row(
            "Analyze only when idle" if is_en else "Sadece boştayken analiz et",
            "Pauses background analysis while playing or interacting" if is_en else "Müzik çalarken veya etkileşimdeyken arka plan analizini bekletir",
            self.toggle_analysis_idle, add_divider=True
        )

        self.combo_analysis_cpu = QComboBox(card_analysis)
        self.combo_analysis_cpu.setFixedWidth(180)
        self.combo_analysis_cpu.addItem("Lowest (1 Thread)" if is_en else "En Düşük (1 İş Parçacığı)", "lowest")
        self.combo_analysis_cpu.addItem("Low (Background)" if is_en else "Düşük (Arka Plan)", "low")
        self.combo_analysis_cpu.addItem("Normal (2 Threads)" if is_en else "Normal (2 İş Parçacığı)", "normal")
        saved_cpu = self.db.get_setting("analysis_cpu_priority", "lowest")
        idx_cpu = self.combo_analysis_cpu.findData(saved_cpu)
        if idx_cpu >= 0:
            self.combo_analysis_cpu.setCurrentIndex(idx_cpu)
        self.combo_analysis_cpu.currentIndexChanged.connect(lambda: self._auto_save("analysis_cpu_priority", self.combo_analysis_cpu.currentData()))
        card_analysis.add_row(
            "CPU priority" if is_en else "CPU önceliği",
            "Processor priority used during audio analysis" if is_en else "Analiz sırasında kullanılacak işlemci önceliği",
            self.combo_analysis_cpu, add_divider=True
        )

        mood_box = QWidget(card_analysis)
        mood_lay = QHBoxLayout(mood_box)
        mood_lay.setContentsMargins(0, 0, 0, 0)
        mood_lay.setSpacing(6)
        btn_mood_edit = QPushButton("Mood Thresholds…" if is_en else "Ruh Hali Eşikleri…", mood_box)
        btn_mood_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_mood_edit.setStyleSheet("QPushButton { background: #232328; border: 1px solid rgba(255,255,255,0.12); border-radius: 6px; color: #FFFFFF; font-size: 11.5px; padding: 5px 12px; } QPushButton:hover { background: #2E2E34; }")
        btn_mood_edit.clicked.connect(self._open_mood_thresholds_dialog)
        mood_lay.addWidget(btn_mood_edit)

        btn_health = QPushButton("Library Health" if is_en else "Kitaplık Sağlığı", mood_box)
        btn_health.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_health.setStyleSheet("QPushButton { background: rgba(255,77,94,0.16); border: 1px solid rgba(255,77,94,0.35); border-radius: 6px; color: #FF4D5E; font-size: 11.5px; font-weight: 700; padding: 5px 12px; } QPushButton:hover { background: rgba(255,77,94,0.28); color: #FFFFFF; }")
        btn_health.clicked.connect(lambda: (self.close_overlay(), self.open_health_requested.emit()))
        mood_lay.addWidget(btn_health)
        card_analysis.add_row(
            "Mood Rules & Health" if is_en else "Ruh Hali Kuralları & Sağlık",
            "Customize BPM/energy thresholds or open Library Health scanner" if is_en else "Sakin, Odak, Enerjik, Spor, Gece, Mutlu eşiklerini düzenleyin",
            mood_box, add_divider=False
        )

        layout.addWidget(card_analysis)
        layout.addStretch()

    def _toggle_analysis_pause_clicked(self):
        is_en = (get_language() == "en")
        self._analysis_paused = not self._analysis_paused
        self.btn_analysis_pause.setText(("Resume" if is_en else "Devam Et") if self._analysis_paused else ("Pause" if is_en else "Duraklat"))
        self.analysis_pause_toggled.emit(self._analysis_paused)

    def update_analysis_progress(self, analyzed: int, total: int, paused: Optional[bool] = None):
        is_en = (get_language() == "en")
        if hasattr(self, "lbl_analysis_prog"):
            self.lbl_analysis_prog.setText(f"{analyzed:,} / {total:,}".replace(",", "."))
        if paused is not None and hasattr(self, "btn_analysis_pause"):
            self._analysis_paused = paused
            self.btn_analysis_pause.setText(("Resume" if is_en else "Devam Et") if paused else ("Pause" if is_en else "Duraklat"))

    def _open_mood_thresholds_dialog(self):
        from PySide6.QtWidgets import QDialog, QFormLayout, QDoubleSpinBox, QDialogButtonBox
        from mood_engine import load_mood_thresholds, save_mood_thresholds, MOOD_METADATA

        dlg = QDialog(self)
        dlg.setWindowTitle("Ruh Hali Eşikleri (BPM & Enerji)")
        dlg.setMinimumWidth(420)
        dlg.setStyleSheet("QDialog { background: #141416; color: #FFFFFF; } QLabel { color: #E4E4E7; }")
        lay = QVBoxLayout(dlg)
        form = QFormLayout()
        thresholds = load_mood_thresholds(self.db)
        spins = {}
        for m in MOOD_METADATA:
            mid = m["id"]
            th = thresholds[mid]
            row_w = QWidget(dlg)
            rl = QHBoxLayout(row_w)
            rl.setContentsMargins(0, 0, 0, 0)
            key_bpm = "max_bpm" if "max_bpm" in th else "min_bpm"
            sp_bpm = QDoubleSpinBox(row_w)
            sp_bpm.setRange(40, 220)
            sp_bpm.setValue(th[key_bpm])
            sp_bpm.setPrefix("Max BPM: " if key_bpm == "max_bpm" else "Min BPM: ")
            rl.addWidget(sp_bpm)

            key_en = "max_energy" if "max_energy" in th else "min_energy"
            sp_en = QDoubleSpinBox(row_w)
            sp_en.setRange(0.05, 1.0)
            sp_en.setSingleStep(0.05)
            sp_en.setValue(th[key_en])
            sp_en.setPrefix("Max E: " if key_en == "max_energy" else "Min E: ")
            rl.addWidget(sp_en)

            spins[mid] = (key_bpm, sp_bpm, key_en, sp_en)
            form.addRow(m["name_tr"], row_w)
        lay.addLayout(form)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)

        if dlg.exec() == QDialog.DialogCode.Accepted:
            for mid, (kb, sb, ke, se) in spins.items():
                thresholds[mid][kb] = float(sb.value())
                thresholds[mid][ke] = float(se.value())
            save_mood_thresholds(self.db, thresholds)
            self._auto_save("mood_thresholds_json", self.db.get_setting("mood_thresholds_json", ""))

    def _add_watched_folder_prompt(self):
        from PySide6.QtWidgets import QFileDialog
        from pathlib import Path
        is_en = (get_language() == "en")
        d = QFileDialog.getExistingDirectory(self, "Select Watched Music Folder" if is_en else "İzlenecek Müzik Klasörü Seç", str(Path.home()))
        if d:
            self.db.add_watched_folder(d)
            cnt = len(self.db.get_watched_folders())
            self.lbl_watch_count.setText(f"{cnt} folder(s)" if is_en else f"{cnt} klasör")
            self.watched_folders_changed.emit()
            self._show_saved_pill()

    def _clear_watched_folders(self):
        is_en = (get_language() == "en")
        for f in self.db.get_watched_folders():
            self.db.remove_watched_folder(f)
        self.lbl_watch_count.setText("0 folder(s)" if is_en else "0 klasör")
        self.watched_folders_changed.emit()
        self._show_saved_pill()

    # -------------------------------------------------------------
    # SAYFA 5: GELİŞMİŞ VE TEHLİKELİ BÖLGE
    # -------------------------------------------------------------
    def _build_page_advanced(self, page_widget):
        layout = page_widget.content_layout
        is_en = (get_language() == "en")
        self._add_page_header(
            layout,
            "Advanced" if is_en else "Gelişmiş",
            "Advanced network tools, Wi-Fi remote, and factory reset." if is_en else "Gelişmiş ağ araçları, Wi-Fi kumanda ve fabrika ayarlarına sıfırlama."
        )

        # Wi-Fi Kumanda
        self._add_section_title(layout, "WI-FI REMOTE CONTROL" if is_en else "Wİ-Fİ UZAKTAN KUMANDA")
        card_wifi = SettingsCard(page_widget)

        self.toggle_remote = AnimatedToggle(
            checked=(self.db.get_setting("remote_server_enabled", "0") == "1"),
            parent=card_wifi
        )
        card_wifi.add_row(
            "Wi-Fi Remote Control" if is_en else "Wi-Fi Uzaktan Kumanda",
            "Control Pikap from your phone on the same network (Token protected)" if is_en else "Aynı ağdaki telefonunuzdan Pikap'ı kontrol edin (Token korumalı)",
            self.toggle_remote,
            add_divider=True
        )

        self.lbl_wifi_url = QLabel("Off" if is_en else "Kapalı", card_wifi)
        self.lbl_wifi_url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_wifi_url.setStyleSheet("color: #10B981; font-weight: 700; font-size: 12px; border:none; background:transparent;")
        card_wifi.add_row(
            "Mobile Remote Address" if is_en else "Mobil Kumanda Adresi",
            "Open the URL with token in your phone browser" if is_en else "Token içeren adresi telefon tarayıcısından açın",
            self.lbl_wifi_url, add_divider=True
        )

        self.lbl_wifi_qr = QLabel(card_wifi)
        self.lbl_wifi_qr.setFixedSize(120, 120)
        self.lbl_wifi_qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_wifi_qr.setStyleSheet("background: transparent; border: none; color: #7E7E87; font-size: 11px;")
        card_wifi.add_row(
            "QR Code" if is_en else "QR Kod",
            "Scan to connect quickly (if qrcode package is installed)" if is_en else "Tarayarak hızlı bağlanın (qrcode paketi varsa)",
            self.lbl_wifi_qr, add_divider=False
        )

        self.toggle_remote.toggled.connect(self._on_remote_toggled)
        self._refresh_wifi_info()
        layout.addWidget(card_wifi)

        # Sistem, Günlükler ve Taşınabilir Mod
        self._add_section_title(layout, "SYSTEM, LOGS & PORTABLE MODE" if is_en else "SİSTEM, GÜNLÜK VE TAŞINABİLİR MOD")
        card_sys_adv = SettingsCard(page_widget)

        btn_assoc = QPushButton("Associate" if is_en else "İlişkilendir", card_sys_adv)
        btn_assoc.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_assoc.setStyleSheet("QPushButton { background: #232328; border: 1px solid rgba(255,255,255,0.12); border-radius: 6px; color: #FFFFFF; font-size: 11.5px; padding: 6px 12px; } QPushButton:hover { background: #2E2E34; }")
        btn_assoc.clicked.connect(self._register_windows_assoc)
        card_sys_adv.add_row(
            "Windows File Associations" if is_en else "Windows Dosya İlişkilendirme",
            "Open .mp3, .flac, .m4a, .wav files with Pikap on double-click" if is_en else ".mp3, .flac, .m4a, .wav dosyalarına çift tıklayınca Pikap ile açılır",
            btn_assoc, add_divider=True
        )

        btn_logs = QPushButton("Open Logs" if is_en else "Günlüğü Aç", card_sys_adv)
        btn_logs.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_logs.setStyleSheet("QPushButton { background: #232328; border: 1px solid rgba(255,255,255,0.12); border-radius: 6px; color: #FFFFFF; font-size: 11.5px; padding: 6px 12px; } QPushButton:hover { background: #2E2E34; }")
        btn_logs.clicked.connect(self._open_logs_clicked)
        card_sys_adv.add_row(
            "Crash Logs" if is_en else "Hata Günlüğü (Crash Logs)",
            "Crashes and errors are saved to pikap.log" if is_en else "Çökmeler ve hatalar pikap.log dosyasına kaydedilir",
            btn_logs, add_divider=True
        )

        from db import is_portable_mode, set_portable_mode
        self.toggle_portable = AnimatedToggle(is_portable_mode(), self._accent_color.name(), card_sys_adv)
        self.toggle_portable.toggled.connect(lambda val: (set_portable_mode(val), self._show_saved_pill()))
        card_sys_adv.add_row(
            "Portable Mode" if is_en else "Taşınabilir Mod (Portable Mode)",
            (f"Active data folder: {self.db.app_dir}" if is_en else f"Aktif veri klasörü: {self.db.app_dir}"),
            self.toggle_portable, add_divider=False
        )
        layout.addWidget(card_sys_adv)

        # Tehlikeli Bölge (Kullanıcının talimatı doğrultusunda)
        self._add_section_title(layout, "DANGER ZONE" if is_en else "TEHLİKELİ BÖLGE")
        card_danger = SettingsCard(page_widget)
        card_danger.setStyleSheet("""
            SettingsCard {
                background-color: #1B1416;
                border: 1px solid rgba(255, 77, 94, 0.20);
                border-radius: 12px;
            }
        """)

        btn_reset_danger = QPushButton("Reset Settings…" if is_en else "Ayarları Sıfırla…", card_danger)
        btn_reset_danger.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_reset_danger.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: 1px solid rgba(255, 77, 94, 0.40);
                border-radius: 6px;
                color: #FF4D5E;
                font-size: 12px;
                font-weight: 700;
                padding: 6px 14px;
            }
            QPushButton:hover {
                background: rgba(255, 77, 94, 0.18);
                color: #FFFFFF;
                border-color: #FF4D5E;
            }
        """)
        btn_reset_danger.clicked.connect(self._reset_defaults_prompt)
        card_danger.add_row(
            "Reset to Default Settings" if is_en else "Varsayılan Ayarlara Sıfırla",
            "Resets all theme, audio, and UI preferences to factory defaults. Your songs are not deleted." if is_en else "Tüm tema, ses ve arayüz tercihleri fabrika ayarlarına döner. Şarkılarınız silinmez.",
            btn_reset_danger, add_divider=False
        )
        layout.addWidget(card_danger)

        layout.addStretch()

    # -------------------------------------------------------------
    # YARDIMCI BİLEŞEN VE DÜZENLEYİCİLER
    # -------------------------------------------------------------
    def _create_scrollable_page(self):
        scroll = QScrollArea(self.pages_stack)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("background: transparent; border: none;")

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        container.content_layout = QVBoxLayout(container)
        container.content_layout.setContentsMargins(4, 0, 16, 20)
        container.content_layout.setSpacing(12)

        scroll.setWidget(container)
        scroll.content_layout = container.content_layout
        return scroll

    def _add_page_header(self, layout, title: str, desc: str):
        col = QVBoxLayout()
        col.setSpacing(2)

        lbl_t = QLabel(title)
        lbl_t.setStyleSheet("font-size: 24px; font-weight: 800; color: #FFFFFF; border:none; background:transparent;")
        col.addWidget(lbl_t)

        lbl_d = QLabel(desc)
        lbl_d.setStyleSheet("font-size: 13px; color: #8E8E93; border:none; background:transparent;")
        col.addWidget(lbl_d)

        layout.addLayout(col)
        layout.addSpacing(6)

    def _add_section_title(self, layout, title: str):
        lbl = QLabel(title)
        lbl.setStyleSheet("font-size: 11px; font-weight: 700; color: #6B6B73; letter-spacing: 0.08em; padding-left: 2px; margin-top: 6px; border:none; background:transparent;")
        layout.addWidget(lbl)

    def _switch_tab(self, index: int):
        self.pages_stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            is_active = (i == index)
            accent_hex = self._accent_color.name()
            is_light = getattr(self, "_is_light", False)
            active_bg = "rgba(0, 0, 0, 0.06)" if is_light else "rgba(255, 255, 255, 0.07)"
            active_fg = "#1C1C1E" if is_light else "#FFFFFF"
            if is_active:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {active_bg};
                        border: none;
                        border-left: 3px solid {accent_hex};
                        border-radius: 8px;
                        color: {active_fg};
                        font-weight: 700;
                        font-size: 13px;
                        text-align: left;
                        padding-left: 10px;
                    }}
                """)
            else:
                btn.setStyleSheet("""
                    QPushButton {
                        background: transparent;
                        border: none;
                        border-left: 3px solid transparent;
                        border-radius: 8px;
                        color: #8E8E93;
                        font-weight: 500;
                        font-size: 13px;
                        text-align: left;
                        padding-left: 10px;
                    }
                    QPushButton:hover {
                        color: #FFFFFF;
                        background-color: rgba(255, 255, 255, 0.04);
                    }
                """)

    def _auto_save(self, key: str, value: Any):
        """Ayarları anında veritabanına yazar ve uygulamanın canlı güncellenmesini tetikler."""
        self.db.set_setting(key, value)

        # Değişiklik sözlüğünü yay
        current_data = {
            "key_changed": key,
            key: value,
            "theme_mode": self.db.get_setting("theme_mode", "dark"),
            "language": self.db.get_setting("language", "tr"),
            "accent_mode": self.db.get_setting("accent_mode", "auto"),
            "crossfade": int(self.db.get_setting("crossfade", "0")),
            "bg_type": self.db.get_setting("bg_type", "off"),
            "bg_intensity": float(self.db.get_setting("bg_intensity", "0.6")),
            "bg_fps": int(self.db.get_setting("bg_fps", "30")),
            "normalize_enabled": self.db.get_setting("normalize_enabled", "0") == "1",
            "visualizer_enabled": self.db.get_setting("visualizer_enabled", "1") == "1",
            "gapless_enabled": self.db.get_setting("gapless_enabled", "0") == "1",
            "smart_autoplay": self.db.get_setting("smart_autoplay", "1") == "1",
            "bg_playback_enabled": self.db.get_setting("bg_playback_enabled", "1") == "1",
            "keep_awake_enabled": self.db.get_setting("keep_awake_enabled", "0") == "1",
            "smtc_enabled": self.db.get_setting("smtc_enabled", "1") == "1",
            "progress_bar_style": self.db.get_setting("progress_bar_style", "waveform"),
            "home_show_moods": self.db.get_setting("home_show_moods", "1") == "1",
            "home_show_year_ago": self.db.get_setting("home_show_year_ago", "1") == "1",
            "home_show_forgotten": self.db.get_setting("home_show_forgotten", "1") == "1",
            "analysis_enabled": self.db.get_setting("analysis_enabled", "1") == "1",
            "analysis_idle_only": self.db.get_setting("analysis_idle_only", "0") == "1",
            "analysis_cpu_priority": self.db.get_setting("analysis_cpu_priority", "lowest"),
        }
        self.settings_changed.emit(current_data)
        self._show_saved_pill()

    def _show_saved_pill(self):
        # Sağ alt köşede 2 sn'lik 'Kaydedildi' bildirimi
        card_w = self.card.width()
        card_h = self.card.height()
        self.saved_pill.move(card_w - 120, card_h - 40)
        self.saved_pill.setVisible(True)
        self.saved_pill.raise_()
        self._save_toast_timer.start()

    def _hide_saved_pill(self):
        self.saved_pill.setVisible(False)

    def _reset_defaults_prompt(self):
        reply = QMessageBox.question(
            self,
            "Ayarları Sıfırla",
            "Tüm ayarlar varsayılana dönecek. Şarkılarınız silinmez.\nDevam etmek istiyor musunuz?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            defaults = {
                "theme_mode": "dark",
                "language": "tr",
                "accent_mode": "auto",
                "bg_type": "off",
                "bg_intensity": "0.6",
                "crossfade": 0,
                "normalize_enabled": "0",
                "visualizer_enabled": "1",
                "gapless_enabled": "0",
                "smart_autoplay": "1",
                "bg_playback_enabled": "1",
                "keep_awake_enabled": "0",
                "smtc_enabled": "1",
            }
            for k, v in defaults.items():
                self.db.set_setting(k, v)

            # UI elemanlarını geri yükle
            self.theme_selector.set_current_theme("dark")
            self.seg_lang.set_selected("tr")
            self.accent_picker.set_current("auto")
            self.slider_cf.setValue(0)
            self.toggle_norm.setChecked(False)
            self.toggle_visualizer.setChecked(True)
            self.toggle_gapless.setChecked(False)
            self.toggle_autoplay.setChecked(True)
            self.toggle_bg_play.setChecked(True)
            self.toggle_keep_awake.setChecked(False)
            self.toggle_smtc.setChecked(True)

            self._auto_save("theme_mode", "dark")
            self._show_saved_pill()

    def _run_metadata_fix(self):
        self.lbl_fix_status.setText("⏳ Arka planda düzeltiliyor…")
        from PySide6.QtCore import QThread, QObject, Signal as QSignal

        class Worker(QObject):
            done = QSignal(int)
            def __init__(self, db):
                super().__init__()
                self.db = db
            def run(self):
                try:
                    from tagger import fix_track_metadata
                    songs = self.db.get_songs()
                    c = 0
                    for s in songs:
                        r = fix_track_metadata(s, self.db.covers_dir, self.db)
                        if r.get("title") != s.get("title"):
                            c += 1
                    self.done.emit(c)
                except Exception:
                    self.done.emit(0)

        self._thread = QThread()
        self._worker = Worker(self.db)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.done.connect(lambda count: self.lbl_fix_status.setText(f"✓ {count} şarkı düzeltildi!"))
        self._worker.done.connect(self._thread.quit)
        self._thread.start()

    def _open_logs_clicked(self):
        from logger_setup import open_logs_folder
        open_logs_folder(self.db.app_dir)

    def _on_remote_toggled(self, checked: bool):
        self.db.set_setting("remote_server_enabled", "1" if checked else "0")
        self.settings_changed.emit({"remote_server_enabled": checked})
        self._refresh_wifi_info()

    def _refresh_wifi_info(self):
        is_en = (get_language() == "en")
        p = self.parent()
        remote = getattr(p, "remote", None) if p else None
        if remote and remote.is_running():
            self.lbl_wifi_url.setText(remote.get_url())
            qr = remote.get_qr_pixmap(120)
            if qr:
                self.lbl_wifi_qr.setPixmap(qr)
            else:
                self.lbl_wifi_qr.setText("Use text URL" if is_en else "Metin URL kullanın")
        else:
            self.lbl_wifi_url.setText("Off" if is_en else "Kapalı")
            self.lbl_wifi_qr.clear()
            self.lbl_wifi_qr.setText("—")

    def _register_windows_assoc(self):
        from pikap_platform.windows_assoc import register_file_associations
        is_en = (get_language() == "en")
        ok = register_file_associations()
        if ok:
            QMessageBox.information(
                self,
                "File Associations" if is_en else "Dosya İlişkilendirme",
                "Audio files (.mp3, .flac, .m4a, .wav, .ogg) are now associated with Pikap!" if is_en else "Ses dosyaları (.mp3, .flac, .m4a, .wav, .ogg) Pikap ile ilişkilendirildi!"
            )
        else:
            QMessageBox.warning(
                self,
                "Error" if is_en else "Hata",
                "Could not register file associations right now." if is_en else "Dosya ilişkilendirmesi şu an yapılamadı."
            )

    def set_theme_mode(self, theme: str):
        is_light = (theme == "light")
        self._is_light = is_light
        card_bg = "#F5F5F7" if is_light else "#141416"
        card_border = "rgba(0, 0, 0, 0.10)" if is_light else "rgba(255, 255, 255, 0.08)"
        side_bg = "#ECECEF" if is_light else "#111113"
        side_border = "rgba(0, 0, 0, 0.08)" if is_light else "rgba(255, 255, 255, 0.06)"
        row_card_bg = "#FFFFFF" if is_light else "#1B1B1F"
        row_card_border = "rgba(0, 0, 0, 0.08)" if is_light else "rgba(255, 255, 255, 0.06)"
        title_col = "#1C1C1E" if is_light else "#F5F5F7"
        desc_col = "#636366" if is_light else "#A1A1AA"

        self.card.setStyleSheet(f"""
            QFrame#settingsModalCard {{
                background-color: {card_bg};
                border: 1px solid {card_border};
                border-radius: 16px;
            }}
        """)
        if hasattr(self, "_sidebar_frame"):
            self._sidebar_frame.setStyleSheet(f"""
                QFrame {{
                    background-color: {side_bg};
                    border-top-left-radius: 16px;
                    border-bottom-left-radius: 16px;
                    border-right: 1px solid {side_border};
                }}
            """)
        self.lbl_app.setStyleSheet(
            f"color: {title_col}; font-size: 18px; font-weight: 800; padding: 4px 10px 14px 10px; border:none; background:transparent;"
        )
        for sc in self.findChildren(SettingsCard):
            sc.setStyleSheet(f"""
                SettingsCard {{
                    background-color: {row_card_bg};
                    border: 1px solid {row_card_border};
                    border-radius: 12px;
                }}
            """)
        for sr in self.findChildren(SettingRow):
            sr.lbl_title.setStyleSheet(
                f"border: none; background: transparent; padding: 0; color: {title_col}; font-size: 14px; font-weight: 600;"
            )
            if hasattr(sr, "lbl_desc"):
                sr.lbl_desc.setStyleSheet(
                    f"border: none; background: transparent; padding: 0; color: {desc_col}; font-size: 12.5px; font-weight: 400;"
                )
        for lbl in self.findChildren(QLabel):
            obj = lbl.objectName()
            if obj not in ("settingRowTitle", "settingRowDesc") and lbl is not self.lbl_app:
                ss = lbl.styleSheet() or ""
                if "#FFFFFF" in ss or "#1C1C1E" in ss:
                    lbl.setStyleSheet(ss.replace("#FFFFFF", title_col).replace("#1C1C1E", title_col))
        close_bg = "#FFFFFF" if is_light else "#1B1B1F"
        close_hover = "#E5E5EA" if is_light else "#28282E"
        close_bd = "rgba(0, 0, 0, 0.10)" if is_light else "rgba(255, 255, 255, 0.08)"
        close_ic = "#1C1C1E" if is_light else "#A1A1AA"
        self.btn_close.setIcon(IconRenderer.get_icon("close", 14, close_ic))
        self.btn_close.setStyleSheet(f"""
            QPushButton {{
                background: {close_bg};
                border: 1px solid {close_bd};
                border-radius: 15px;
            }}
            QPushButton:hover {{
                background: {close_hover};
                color: {title_col};
            }}
        """)
        for seg in self.findChildren(SegmentedControl):
            if hasattr(seg, "set_theme_mode"):
                seg.set_theme_mode(theme)
        for ap in self.findChildren(AccentColorPickerWidget):
            if hasattr(ap, "set_theme_mode"):
                ap.set_theme_mode(theme)
        cb_bg = "#F2F2F7" if is_light else "#232328"
        cb_bd = "rgba(0, 0, 0, 0.12)" if is_light else "rgba(255, 255, 255, 0.10)"
        cb_fg = "#1C1C1E" if is_light else "#F5F5F7"
        cb_arrow = "#636366" if is_light else "#A1A1AA"
        cb_pop = "#FFFFFF" if is_light else "#1E1E22"
        cb_sel = "rgba(0, 0, 0, 0.08)" if is_light else "rgba(255, 255, 255, 0.10)"
        for cb in self.findChildren(QComboBox):
            cb.setStyleSheet(f"""
                QComboBox {{
                    background-color: {cb_bg};
                    color: {cb_fg};
                    border: 1px solid {cb_bd};
                    border-radius: 8px;
                    padding: 6px 28px 6px 12px;
                    font-size: 13px;
                    min-height: 24px;
                }}
                QComboBox::drop-down {{
                    subcontrol-origin: padding;
                    subcontrol-position: center right;
                    width: 24px;
                    border: none;
                    background: transparent;
                }}
                QComboBox::down-arrow {{
                    image: none;
                    width: 0;
                    height: 0;
                    border-left: 4px solid transparent;
                    border-right: 4px solid transparent;
                    border-top: 5px solid {cb_arrow};
                    margin-right: 8px;
                }}
                QComboBox QAbstractItemView {{
                    background-color: {cb_pop};
                    color: {cb_fg};
                    border: 1px solid {cb_bd};
                    border-radius: 8px;
                    selection-background-color: {cb_sel};
                    selection-color: {cb_fg};
                    padding: 4px;
                    outline: none;
                }}
            """)
        self._switch_tab(self.pages_stack.currentIndex())

    # -------------------------------------------------------------
    # MODAL KATMAN (OVERLAY) DAVRANIŞLARI
    # -------------------------------------------------------------
    def open_overlay(self):
        """Overlay'i ana pencere geometrisine göre açar."""
        if self.parentWidget():
            self.setGeometry(self.parentWidget().rect())
            if hasattr(self.parentWidget(), "_resolve_theme_mode"):
                raw_t = self.db.get_setting("theme_mode", "dark")
                self.set_theme_mode(self.parentWidget()._resolve_theme_mode(raw_t))
        self.setVisible(True)
        self.raise_()
        self.setFocus()

    def close_overlay(self):
        self.setVisible(False)

    def paintEvent(self, event):
        """Arka planı %60 karartılmış yarı saydam siyah çizer."""
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 150))

    def mousePressEvent(self, event: QMouseEvent):
        """Kartın dışına tıklandığında overlay'i kapat."""
        if not self.card.geometry().contains(event.pos()):
            self.close_overlay()
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent):
        """Esc tuşuna basıldığında overlay'i kapat."""
        if event.key() == Qt.Key.Key_Escape:
            self.close_overlay()
            event.accept()
        else:
            super().keyPressEvent(event)


# Geriye dönük uyumluluk için alias
SettingsDialog = SettingsOverlay
