"""
Pikap - DJ Mix & Ton Stüdyosu + Şarkı Intro/Outro Kırpma Penceresi
Canlı 3-Bant Bas / Vokal / Tiz sürgüleri, DJ ön ayarları (Spotify Punch, Apple Hi-Fi,
Club Bass, Gece Akustik, Vokal Odak), Tempo (0.75x–1.35x), Crossfade, BPM Automix,
Karaoke Vokal Kesici, Sessizlik Atlama, Uzamsal Sanallaştırıcı ve PCM Ambiyans Sentezleyici.
"""

from typing import Dict, Any, Optional, Tuple
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSlider, QFrame, QComboBox, QSpinBox
)
from PySide6.QtGui import QColor
from PySide6.QtCore import Qt, Signal

from ui.toggle import AnimatedToggle


DJ_STUDIO_PRESETS: Dict[str, Dict[str, Any]] = {
    "Spotify Punch": {"bass": 3.5, "vocal": 1.5, "treble": 2.5, "punch": True, "spatial": True},
    "Apple Hi-Fi": {"bass": 1.0, "vocal": 1.0, "treble": 2.0, "punch": False, "spatial": True},
    "Club Bass": {"bass": 7.5, "vocal": -1.0, "treble": 3.0, "punch": True, "spatial": True},
    "Gece Akustik": {"bass": 2.0, "vocal": 2.5, "treble": -1.5, "punch": False, "spatial": False},
    "Vokal Odak": {"bass": -2.5, "vocal": 6.0, "treble": 1.5, "punch": True, "spatial": False},
}


class DJStudioDialog(QDialog):
    """DJ Mix & Ton Stüdyosu Kontrol Penceresi."""

    dsp_changed = Signal(dict)
    tempo_changed = Signal(float)
    crossfade_changed = Signal(int)
    ambience_changed = Signal(str, int)  # (mode, volume)

    def __init__(self, state: Dict[str, Any], accent_color: QColor = None, parent=None):
        super().__init__(parent)
        self._state = dict(state or {})
        self._accent = accent_color or QColor("#FF4D5E")
        self.setWindowTitle("DJ Mix & Ton Stüdyosu")
        self.setFixedSize(640, 610)
        self.setStyleSheet("""
            QDialog {
                background-color: #141416;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 14px;
            }
            QLabel { background: transparent; color: #F5F5F7; }
        """)
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        # 1. Üst Başlık & Hızlı DJ Ön Ayarları
        top = QHBoxLayout()
        title = QLabel("DJ Mix & Ton Stüdyosu", self)
        title.setStyleSheet("font-size: 19px; font-weight: 800; color: #FFFFFF;")
        top.addWidget(title)
        top.addStretch()

        badge = QLabel("32-BIT STUDIO DSP", self)
        badge.setStyleSheet(
            f"color: {self._accent.name()}; background: rgba(255,255,255,0.06); "
            "border: 1px solid rgba(255,255,255,0.12); border-radius: 6px; "
            "font-size: 10px; font-weight: 800; padding: 3px 8px;"
        )
        top.addWidget(badge)
        root.addLayout(top)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        for pname in DJ_STUDIO_PRESETS.keys():
            bp = QPushButton(pname, self)
            bp.setCursor(Qt.CursorShape.PointingHandCursor)
            bp.setStyleSheet(
                "QPushButton { background: #1B1B1F; color: #D4D4D8; border: 1px solid rgba(255,255,255,0.10); "
                "border-radius: 14px; font-size: 11.5px; font-weight: 600; padding: 5px 12px; }"
                "QPushButton:hover { background: #27272E; color: #FFFFFF; }"
            )
            bp.clicked.connect(lambda _, n=pname: self._apply_preset(n))
            preset_row.addWidget(bp)
        preset_row.addStretch()
        root.addLayout(preset_row)

        # 2. 3-Bant Bas / Vokal / Tiz + Tempo + Crossfade
        tone_card = QFrame(self)
        tone_card.setStyleSheet(
            "QFrame { background: #1B1B1F; border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; }"
        )
        tc_l = QVBoxLayout(tone_card)
        tc_l.setContentsMargins(16, 14, 16, 14)
        tc_l.setSpacing(10)

        self.sl_bass, self.lbl_bass_v = self._add_slider_row(
            tc_l, "Bas (20–220 Hz)", -120, 120, int(round(float(self._state.get("bass_db", 0.0)) * 10)),
            lambda v: f"{v/10.0:+.1f} dB", self._emit_dsp
        )
        self.sl_vocal, self.lbl_vocal_v = self._add_slider_row(
            tc_l, "Vokal / Mid (220–3600 Hz)", -120, 120, int(round(float(self._state.get("vocal_db", 0.0)) * 10)),
            lambda v: f"{v/10.0:+.1f} dB", self._emit_dsp
        )
        self.sl_treble, self.lbl_treble_v = self._add_slider_row(
            tc_l, "Tiz / Air (3.6–20 kHz)", -120, 120, int(round(float(self._state.get("treble_db", 0.0)) * 10)),
            lambda v: f"{v/10.0:+.1f} dB", self._emit_dsp
        )
        self.sl_tempo, self.lbl_tempo_v = self._add_slider_row(
            tc_l, "Tempo (DJ Hız)", 75, 135, int(round(float(self._state.get("tempo", 1.0)) * 100)),
            lambda v: f"{v/100.0:.2f}x", lambda v: self.tempo_changed.emit(v / 100.0)
        )
        self.sl_xfade, self.lbl_xfade_v = self._add_slider_row(
            tc_l, "Crossfade Süresi", 0, 12, int(self._state.get("crossfade", 4)),
            lambda v: f"{v} sn" if v > 0 else "Gapless", lambda v: self.crossfade_changed.emit(int(v))
        )
        root.addWidget(tone_card)

        # 3. Stüdyo DSP Anahtarları
        dsp_card = QFrame(self)
        dsp_card.setStyleSheet(
            "QFrame { background: #1B1B1F; border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; }"
        )
        dc_l = QVBoxLayout(dsp_card)
        dc_l.setContentsMargins(16, 12, 16, 12)
        dc_l.setSpacing(8)

        self.tg_punch = self._add_toggle_row(
            dc_l, "Spotify Punch DSP (3-Bant Multi-Band + True-Peak Limiter)",
            bool(self._state.get("punch_enabled", False))
        )
        self.tg_karaoke = self._add_toggle_row(
            dc_l, "Karaoke Vokal Kesici (350–3600 Hz / -10.5 dB)",
            bool(self._state.get("karaoke_enabled", False))
        )
        self.tg_spatial = self._add_toggle_row(
            dc_l, "Uzamsal Sanallaştırıcı (Geniş Sahne Stereo)",
            bool(self._state.get("spatial_enabled", False))
        )
        self.tg_skip_sil = self._add_toggle_row(
            dc_l, "Sessizlik Atlama (Skip Silence)",
            bool(self._state.get("skip_silence_enabled", False))
        )
        self.tg_automix = self._add_toggle_row(
            dc_l, "BPM Akıllı Automix (Tempo Uyumlu Geçiş)",
            bool(self._state.get("bpm_automix", False))
        )
        root.addWidget(dsp_card)

        # 4. Gerçek Zamanlı PCM Ambiyans Sentezleyici (Sıfır Dosya Boyutu)
        amb_card = QFrame(self)
        amb_card.setStyleSheet(
            "QFrame { background: #1B1B1F; border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; }"
        )
        ac_l = QHBoxLayout(amb_card)
        ac_l.setContentsMargins(16, 10, 16, 10)
        ac_l.setSpacing(12)

        lbl_amb = QLabel("Ambiyans Sentezleyici:", amb_card)
        lbl_amb.setStyleSheet("font-size: 13px; font-weight: 600;")
        ac_l.addWidget(lbl_amb)

        self.combo_amb = QComboBox(amb_card)
        self.combo_amb.addItem("Kapalı", "off")
        self.combo_amb.addItem("Analog Plak Çıtırtısı (Vinyl)", "vinyl")
        self.combo_amb.addItem("Yumuşak Yağmur (3-Kutup Pembe)", "rain")
        cur_m = self._state.get("ambience_mode", "off")
        idx_m = self.combo_amb.findData(cur_m)
        if idx_m >= 0:
            self.combo_amb.setCurrentIndex(idx_m)
        self.combo_amb.currentIndexChanged.connect(self._emit_ambience)
        ac_l.addWidget(self.combo_amb, stretch=1)

        self.sl_amb_vol = QSlider(Qt.Orientation.Horizontal, amb_card)
        self.sl_amb_vol.setRange(0, 100)
        self.sl_amb_vol.setValue(int(self._state.get("ambience_vol", 35)))
        self.sl_amb_vol.setFixedWidth(110)
        self.sl_amb_vol.valueChanged.connect(self._emit_ambience)
        ac_l.addWidget(self.sl_amb_vol)

        root.addWidget(amb_card)

        # Alt Kapat Butonu
        bot = QHBoxLayout()
        btn_reset = QPushButton("Tümünü Düzelt (Flat)", self)
        btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_reset.setStyleSheet(
            "QPushButton { background: transparent; color: #A1A1AA; border: 1px solid rgba(255,255,255,0.12); "
            "border-radius: 7px; font-size: 12px; padding: 7px 14px; }"
            "QPushButton:hover { color: #FFFFFF; background: #1B1B1F; }"
        )
        btn_reset.clicked.connect(self._reset_flat)
        bot.addWidget(btn_reset)
        bot.addStretch()

        btn_ok = QPushButton("Kapat", self)
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.setStyleSheet(
            "QPushButton { background: #FFFFFF; color: #0E0E10; border: none; border-radius: 7px; "
            "font-size: 13px; font-weight: 700; padding: 8px 24px; }"
        )
        btn_ok.clicked.connect(self.accept)
        bot.addWidget(btn_ok)
        root.addLayout(bot)

    def _add_slider_row(self, layout, label: str, mn: int, mx: int, val: int, fmt_fn, on_change):
        row = QHBoxLayout()
        row.setSpacing(10)
        lbl = QLabel(label, self)
        lbl.setFixedWidth(190)
        lbl.setStyleSheet("font-size: 12.5px; font-weight: 500; color: #E4E4E7;")
        row.addWidget(lbl)

        sl = QSlider(Qt.Orientation.Horizontal, self)
        sl.setRange(mn, mx)
        sl.setValue(val)
        sl.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(sl, stretch=1)

        val_lbl = QLabel(fmt_fn(val), self)
        val_lbl.setFixedWidth(64)
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        val_lbl.setStyleSheet("font-size: 12px; font-weight: 700; color: #FFFFFF;")
        row.addWidget(val_lbl)

        def _moved(v):
            val_lbl.setText(fmt_fn(v))
            on_change(v)

        sl.valueChanged.connect(_moved)
        layout.addLayout(row)
        return sl, val_lbl

    def _add_toggle_row(self, layout, label: str, checked: bool) -> AnimatedToggle:
        row = QHBoxLayout()
        lbl = QLabel(label, self)
        lbl.setStyleSheet("font-size: 12.5px; font-weight: 500; color: #E4E4E7;")
        row.addWidget(lbl, stretch=1)
        tg = AnimatedToggle(self)
        tg.setChecked(checked)
        tg.toggled.connect(lambda _: self._emit_dsp())
        row.addWidget(tg)
        layout.addLayout(row)
        return tg

    def _apply_preset(self, name: str):
        p = DJ_STUDIO_PRESETS.get(name)
        if not p:
            return
        for sl, v in ((self.sl_bass, int(p["bass"] * 10)), (self.sl_vocal, int(p["vocal"] * 10)), (self.sl_treble, int(p["treble"] * 10))):
            sl.blockSignals(True)
            sl.setValue(v)
            sl.blockSignals(False)
        self.lbl_bass_v.setText(f"{p['bass']:+.1f} dB")
        self.lbl_vocal_v.setText(f"{p['vocal']:+.1f} dB")
        self.lbl_treble_v.setText(f"{p['treble']:+.1f} dB")
        self.tg_punch.setChecked(bool(p["punch"]))
        self.tg_spatial.setChecked(bool(p["spatial"]))
        self._emit_dsp()

    def _reset_flat(self):
        for sl, lbl, txt in (
            (self.sl_bass, self.lbl_bass_v, "+0.0 dB"),
            (self.sl_vocal, self.lbl_vocal_v, "+0.0 dB"),
            (self.sl_treble, self.lbl_treble_v, "+0.0 dB"),
            (self.sl_tempo, self.lbl_tempo_v, "1.00x"),
        ):
            sl.blockSignals(True)
            sl.setValue(100 if sl is self.sl_tempo else 0)
            sl.blockSignals(False)
            lbl.setText(txt)
        for tg in (self.tg_punch, self.tg_karaoke, self.tg_spatial, self.tg_skip_sil):
            tg.blockSignals(True)
            tg.setChecked(False)
            tg.blockSignals(False)
        self.tempo_changed.emit(1.0)
        self._emit_dsp()

    def _emit_dsp(self, _=None):
        self.dsp_changed.emit({
            "bass_db": self.sl_bass.value() / 10.0,
            "vocal_db": self.sl_vocal.value() / 10.0,
            "treble_db": self.sl_treble.value() / 10.0,
            "punch_enabled": self.tg_punch.isChecked(),
            "karaoke_enabled": self.tg_karaoke.isChecked(),
            "spatial_enabled": self.tg_spatial.isChecked(),
            "skip_silence_enabled": self.tg_skip_sil.isChecked(),
            "bpm_automix": self.tg_automix.isChecked(),
        })

    def _emit_ambience(self, _=None):
        mode = str(self.combo_amb.currentData() or "off")
        vol = int(self.sl_amb_vol.value())
        self.ambience_changed.emit(mode, vol)


class TrackTrimDialog(QDialog):
    """Şarkı Bazlı Intro / Outro Kırpma Penceresi (TrackTrimStore)."""

    trim_saved = Signal(int, int, int)  # (song_id, start_ms, end_ms)

    def __init__(self, song: Dict[str, Any], start_ms: int = 0, end_ms: int = 0, parent=None):
        super().__init__(parent)
        self.song = song
        self.duration_sec = max(0, int((song.get("duration") or 0) // 1000))
        self.setWindowTitle("Intro / Outro Kırpma")
        self.setFixedSize(400, 230)
        self.setStyleSheet("""
            QDialog { background-color: #141416; border: 1px solid rgba(255,255,255,0.12); border-radius: 12px; }
            QLabel { color: #F5F5F7; background: transparent; }
            QSpinBox { background: #1B1B1F; color: #FFFFFF; border: 1px solid rgba(255,255,255,0.14); border-radius: 6px; padding: 5px 8px; }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        t = QLabel(f"{song.get('title', '')} — {song.get('artist', '')}", self)
        t.setStyleSheet("font-size: 13.5px; font-weight: 700;")
        root.addWidget(t)

        r1 = QHBoxLayout()
        r1.addWidget(QLabel("Başlangıç (Intro atla, sn):", self))
        self.sp_start = QSpinBox(self)
        self.sp_start.setRange(0, max(0, self.duration_sec - 2))
        self.sp_start.setValue(max(0, start_ms // 1000))
        r1.addWidget(self.sp_start)
        root.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel("Bitiş (Outro kes, sn; 0 = sonuna kadar):", self))
        self.sp_end = QSpinBox(self)
        self.sp_end.setRange(0, max(3600, self.duration_sec))
        self.sp_end.setValue(max(0, end_ms // 1000))
        r2.addWidget(self.sp_end)
        root.addLayout(r2)

        bot = QHBoxLayout()
        btn_rst = QPushButton("Sıfırla", self)
        btn_rst.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rst.setStyleSheet("QPushButton { background: transparent; color: #A1A1AA; border: 1px solid rgba(255,255,255,0.12); border-radius: 6px; padding: 6px 12px; }")
        btn_rst.clicked.connect(lambda: (self.sp_start.setValue(0), self.sp_end.setValue(0)))
        bot.addWidget(btn_rst)
        bot.addStretch()

        btn_save = QPushButton("Kaydet", self)
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.setStyleSheet("QPushButton { background: #FFFFFF; color: #0E0E10; border: none; border-radius: 6px; font-weight: 700; padding: 7px 18px; }")
        btn_save.clicked.connect(self._on_save)
        bot.addWidget(btn_save)
        root.addLayout(bot)

    def _on_save(self):
        s_ms = int(self.sp_start.value()) * 1000
        e_ms = int(self.sp_end.value()) * 1000
        if e_ms > 0 and e_ms <= s_ms + 1000:
            e_ms = 0
        self.trim_saved.emit(int(self.song["id"]), s_ms, e_ms)
        self.accept()
