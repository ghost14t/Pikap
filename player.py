"""
Pikap - Modern Çift Motorlu (Dual-Deck) Ses Çalma Motoru
Gerçek eş-güçlü (equal-power) crossfade, 0 ms boşluksuz (gapless) önyükleme,
logaritmik ses eğrisi, QAudioBufferOutput tabanlı gerçek zamanlı FFT spektrum analizi
ve ffmpeg 10-bant biquad DSP ekolayzer sıcak geçiş (hot-swap) motoru.
"""

import os
import sys
import math
import time
import random
import hashlib
import tempfile
import threading
import subprocess
from collections import deque
from enum import Enum
from pathlib import Path
from typing import List, Dict, Optional, Any, Deque, Tuple

import numpy as np
from PySide6.QtCore import QObject, Signal, QUrl, QTimer
from PySide6.QtMultimedia import (
    QMediaPlayer, QAudioOutput, QMediaDevices, QAudio,
    QAudioFormat
)

try:
    from PySide6.QtMultimedia import QAudioBufferOutput, QAudioBuffer
    _HAS_BUFFER_OUTPUT = True
except Exception:
    QAudioBufferOutput = None
    QAudioBuffer = None
    _HAS_BUFFER_OUTPUT = False


EQ_FREQS = [32, 64, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]


class RepeatMode(str, Enum):
    OFF = "off"
    ALL = "all"
    ONE = "one"


class PlayerController(QObject):
    """Çift deck'li (A/B) modern müzik çalar motoru."""

    # Temel sinyaller
    song_changed = Signal(dict)            # Çalan şarkı değiştiğinde
    playback_state_changed = Signal(bool)  # Çalma durumu (True: çalıyor, False: duraklatıldı)
    position_changed = Signal(int, int)    # (Geçen milisaniye, Toplam milisaniye)
    volume_changed = Signal(int)           # Ses seviyesi (0 - 100)
    repeat_mode_changed = Signal(str)      # "off", "all", "one"
    shuffle_changed = Signal(bool)         # Karıştırma açık/kapalı
    queue_changed = Signal()               # Sıradaki kuyruk değiştiğinde
    error_occurred = Signal(str, dict)     # Hata mesajı

    # Gerçek zamanlı 24-bant FFT spektrum sinyali (0.0 .. 1.0)
    spectrum_updated = Signal(list)

    # Uyku zamanlayıcısı sinyalleri
    sleep_timer_tick = Signal(int)         # Kalan saniye
    sleep_timer_finished = Signal()

    # Çalma hızı & A-B tekrar sinyalleri
    playback_rate_changed = Signal(float)
    ab_loop_changed = Signal(object, object)  # (start_ms | None, end_ms | None)

    # Sonsuz çevrim içi radyo ve cihaz profili sinyalleri
    infinite_radio_needed = Signal(dict)
    audio_device_changed_auto = Signal(str, str)  # (device_id_b64, description)

    # Arka plan DSP EQ hazır sinyali (gen_id, song_id, rendered_wav_path)
    _eq_ready_internal = Signal(int, object, str)

    def __init__(self, parent=None):
        super().__init__(parent)

        # Çift Deck (Deck A & Deck B): gerçek crossfade, gapless ve DSP hot-swap için
        self._output_a = QAudioOutput(self)
        self._player_a = QMediaPlayer(self)
        self._player_a.setAudioOutput(self._output_a)

        self._output_b = QAudioOutput(self)
        self._player_b = QMediaPlayer(self)
        self._player_b.setAudioOutput(self._output_b)

        # Geriye dönük uyumluluk: her zaman aktif deck'i işaret eder
        self.audio_output: QAudioOutput = self._output_a
        self.media_player: QMediaPlayer = self._player_a
        self._inactive_output: QAudioOutput = self._output_b
        self._inactive_player: QMediaPlayer = self._player_b

        # Canlı FFT için QAudioBufferOutput kancaları
        self._buf_out_a = None
        self._buf_out_b = None
        self._last_fft_ts: float = 0.0
        self._fft_window_cache: Dict[int, np.ndarray] = {}
        if _HAS_BUFFER_OUTPUT:
            try:
                self._buf_out_a = QAudioBufferOutput(self)
                self._buf_out_b = QAudioBufferOutput(self)
                self._player_a.setAudioBufferOutput(self._buf_out_a)
                self._player_b.setAudioBufferOutput(self._buf_out_b)
                self._buf_out_a.audioBufferReceived.connect(
                    lambda buf: self._on_audio_buffer(self._player_a, buf)
                )
                self._buf_out_b.audioBufferReceived.connect(
                    lambda buf: self._on_audio_buffer(self._player_b, buf)
                )
            except Exception:
                self._buf_out_a = None
                self._buf_out_b = None

        # Çalma Listesi ve Kuyruk Durumu
        self._playlist: List[Dict[str, Any]] = []
        self._play_order: List[int] = []
        self._current_index: int = -1
        self._user_queue: List[Dict[str, Any]] = []

        # Akış / Radyo durumu ("library" | "stream")
        self._source_kind: str = "library"
        self._current_stream_meta: Optional[Dict[str, Any]] = None

        self._repeat_mode: RepeatMode = RepeatMode.OFF
        self._shuffle_enabled: bool = False
        self._volume: int = 70
        self._is_muted: bool = False
        self._crossfade_sec: int = 4
        self._autoplay_enabled: bool = False
        self._recently_played_ids: Deque[int] = deque(maxlen=20)
        self._smart_autoplay: bool = True
        self._normalize_enabled: bool = False
        self._normalize_gain: float = 1.0
        self._playback_rate: float = 1.0
        self._ab_start_ms: Optional[int] = None
        self._ab_end_ms: Optional[int] = None
        self._db = None
        self._analyses_cache: Dict[int, Dict[str, Any]] = {}

        # Çift Deck Crossfade & Gapless durumu
        self._is_crossfading: bool = False
        self._xfade_outgoing_player: Optional[QMediaPlayer] = None
        self._xfade_outgoing_output: Optional[QAudioOutput] = None
        self._xfade_Outgoing_gain: float = 1.0
        self._xfade_step_idx: int = 0
        self._xfade_total_steps: int = 1
        self._xfade_timer = QTimer(self)
        self._xfade_timer.setInterval(40)
        self._xfade_timer.timeout.connect(self._on_xfade_tick)

        self._gapless_preloaded_song_id: Optional[Any] = None
        self._gapless_preloaded_path: str = ""
        self._suppress_end_for: set = set()

        # 10-Bant Gerçek DSP Ekolayzer + Spotify Punch + Stüdyo DSP Durumu
        self._eq_enabled: bool = False
        self._eq_gains: List[int] = [0] * 10
        self._punch_enabled: bool = False
        self._karaoke_enabled: bool = False
        self._skip_silence_enabled: bool = False
        self._spatial_enabled: bool = False
        self._bass_db: float = 0.0
        self._vocal_db: float = 0.0
        self._treble_db: float = 0.0
        self._bpm_automix: bool = False
        self._infinite_online_radio: bool = False

        # Şarkı bazlı Intro/Outro kırpma durumu
        self._active_trim_start_ms: int = 0
        self._active_trim_end_ms: int = 0
        self._pending_trim_seek_ms: int = 0
        self._trim_outro_triggered: bool = False

        # 30 ms Anti-Pop Başlatma & 120 ms Yumuşak Duraklat/Devam Et Fade
        self._soft_fade_timer = QTimer(self)
        self._soft_fade_timer.setInterval(15)
        self._soft_fade_timer.timeout.connect(self._on_soft_fade_tick)
        self._soft_fade_step: int = 0
        self._soft_fade_steps: int = 8
        self._soft_fade_mode: str = ""  # "in" | "pause" | "antipop"

        # Ambiyans sentezleyici ve cihaz profili izleyici
        try:
            from ambience_synth import AmbienceSynthesizer
            self.ambience = AmbienceSynthesizer(self)
        except Exception:
            self.ambience = None

        self._media_devices = QMediaDevices(self)
        self._last_device_id = self.get_current_audio_device_id()
        try:
            self._media_devices.audioOutputsChanged.connect(self._on_system_audio_outputs_changed)
        except Exception:
            pass

        self._eq_gen: int = 0
        self._eq_cache_dir = Path(tempfile.gettempdir()) / "pikap_eq_cache"
        self._eq_recent_files: Deque[Path] = deque(maxlen=5)
        self._eq_debounce = QTimer(self)
        self._eq_debounce.setSingleShot(True)
        self._eq_debounce.setInterval(200)
        self._eq_debounce.timeout.connect(self._trigger_live_eq_hotswap)
        self._eq_ready_internal.connect(self._on_eq_wav_ready)
        self._is_eq_swapping: bool = False

        # Her iki deck için sinyal bağlantıları
        for pl in (self._player_a, self._player_b):
            pl.positionChanged.connect(lambda pos, p=pl: self._on_deck_position_changed(p, pos))
            pl.durationChanged.connect(lambda dur, p=pl: self._on_deck_duration_changed(p, dur))
            pl.mediaStatusChanged.connect(lambda st, p=pl: self._on_deck_media_status_changed(p, st))
            pl.errorOccurred.connect(lambda err, msg, p=pl: self._on_deck_error(p, err, msg))

        # Uyku Zamanlayıcısı
        self._sleep_seconds_left: int = 0
        self._sleep_fade_factor: float = 1.0
        self._sleep_timer = QTimer(self)
        self._sleep_timer.setInterval(1000)
        self._sleep_timer.timeout.connect(self._on_sleep_tick)

        # Varsayılan ses seviyesi
        self.set_volume(70)

    # ---------------------------------------------------------
    # Ses Eğrisi & Çift Deck Yardımcıları
    # ---------------------------------------------------------
    def _linear_gain_for_slider(self, slider_val: int, norm_gain: Optional[float] = None) -> float:
        if self._is_muted or slider_val <= 0:
            return 0.0
        log_v = max(0.0, min(1.0, slider_val / 100.0))
        lin_v = QAudio.convertVolume(
            log_v,
            QAudio.VolumeScale.LogarithmicVolumeScale,
            QAudio.VolumeScale.LinearVolumeScale
        )
        g = (norm_gain if norm_gain is not None else (self._normalize_gain if self._normalize_enabled else 1.0))
        return max(0.0, min(1.0, float(lin_v) * g * self._sleep_fade_factor))

    def _apply_volume(self, factor: float = 1.0, target_output: Optional[QAudioOutput] = None,
                      norm_gain: Optional[float] = None):
        out = target_output or self.audio_output
        if self._is_muted:
            out.setVolume(0.0)
            return
        base = self._linear_gain_for_slider(self._volume, norm_gain=norm_gain)
        out.setVolume(max(0.0, min(1.0, base * max(0.0, min(1.0, factor)))))

    def _swap_decks(self):
        self.media_player, self._inactive_player = self._inactive_player, self.media_player
        self.audio_output, self._inactive_output = self._inactive_output, self.audio_output

    def _cancel_crossfade(self, stop_inactive: bool = True):
        if self._xfade_timer.isActive():
            self._xfade_timer.stop()
        self._is_crossfading = False
        self._is_eq_swapping = False
        self._xfade_outgoing_player = None
        self._xfade_outgoing_output = None
        if stop_inactive:
            self._suppress_end_for.add(self._inactive_player)
            self._inactive_output.setVolume(0.0)
            self._inactive_player.stop()
            self._suppress_end_for.discard(self._inactive_player)
            self._gapless_preloaded_song_id = None
            self._gapless_preloaded_path = ""
        self._apply_volume(1.0)

    # ---------------------------------------------------------
    # Gerçek Zamanlı FFT Spektrum Analizi (QAudioBufferOutput)
    # ---------------------------------------------------------
    def _on_audio_buffer(self, deck_player: QMediaPlayer, buf):
        if deck_player is not self.media_player:
            return
        now = time.perf_counter()
        if (now - self._last_fft_ts) < 0.028:  # ~35 FPS tavanı
            return
        self._last_fft_ts = now

        try:
            n_frames = buf.frameCount()
            if n_frames < 128:
                return
            fmt = buf.format()
            ch = max(1, fmt.channelCount())
            sr = max(8000, fmt.sampleRate())
            sfmt = fmt.sampleFormat()
            raw = bytes(buf.data())
            if not raw:
                return

            if sfmt == QAudioFormat.SampleFormat.Float:
                arr = np.frombuffer(raw, dtype=np.float32)
            elif sfmt == QAudioFormat.SampleFormat.Int16:
                arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            elif sfmt == QAudioFormat.SampleFormat.Int32:
                arr = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
            elif sfmt == QAudioFormat.SampleFormat.UInt8:
                arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
            else:
                return

            usable = (arr.size // ch) * ch
            if usable < 128 * ch:
                return
            mono = arr[:usable].reshape(-1, ch).mean(axis=1)

            fft_n = min(2048, 1 << (mono.size.bit_length() - 1))
            if fft_n < 128:
                return
            seg = mono[-fft_n:]
            win = self._fft_window_cache.get(fft_n)
            if win is None:
                win = np.hanning(fft_n).astype(np.float32)
                self._fft_window_cache[fft_n] = win

            spec = np.abs(np.fft.rfft(seg * win)) / (fft_n * 0.35)
            freqs = np.fft.rfftfreq(fft_n, d=1.0 / sr)

            # 24 logaritmik frekans bandı (35 Hz .. 15500 Hz)
            edges = np.geomspace(35.0, min(15500.0, sr * 0.48), 25)
            bands: List[float] = []
            for b in range(24):
                lo, hi = edges[b], edges[b + 1]
                mask = (freqs >= lo) & (freqs < hi)
                if np.any(mask):
                    energy = float(np.sqrt(np.mean(spec[mask] ** 2)))
                else:
                    idx_near = int(np.argmin(np.abs(freqs - ((lo + hi) * 0.5))))
                    energy = float(spec[idx_near])

                # Yüksek frekanslarda doğal enerji düşüşünü görsel olarak dengele (+3 dB/oktav tilt)
                tilt = 1.0 + (b / 23.0) * 2.4
                val_db = 20.0 * math.log10(max(energy * tilt, 1e-5))
                # -54 dB .. -6 dB aralığını 0.04 .. 1.0 aralığına eşle
                norm = (val_db + 54.0) / 48.0
                bands.append(max(0.03, min(1.0, norm)))

            self.spectrum_updated.emit(bands)
        except Exception:
            pass

    # ---------------------------------------------------------
    # 10-Bant Gerçek DSP Ekolayzer + Spotify Punch + Stüdyo DSP Motoru
    # ---------------------------------------------------------
    def is_eq_active(self) -> bool:
        has_eq = self._eq_enabled and any(int(g) != 0 for g in self._eq_gains)
        has_tone = (abs(self._bass_db) > 0.1 or abs(self._vocal_db) > 0.1 or abs(self._treble_db) > 0.1)
        return bool(
            has_eq or has_tone or self._punch_enabled or self._karaoke_enabled
            or self._skip_silence_enabled or self._spatial_enabled
        )

    def get_dsp_state(self) -> Dict[str, Any]:
        return {
            "eq_enabled": self._eq_enabled,
            "eq_gains": list(self._eq_gains),
            "punch_enabled": self._punch_enabled,
            "karaoke_enabled": self._karaoke_enabled,
            "skip_silence_enabled": self._skip_silence_enabled,
            "spatial_enabled": self._spatial_enabled,
            "bass_db": self._bass_db,
            "vocal_db": self._vocal_db,
            "treble_db": self._treble_db,
            "bpm_automix": self._bpm_automix,
        }

    def set_studio_dsp(self, punch_enabled: Optional[bool] = None, karaoke_enabled: Optional[bool] = None,
                       skip_silence_enabled: Optional[bool] = None, spatial_enabled: Optional[bool] = None,
                       bass_db: Optional[float] = None, vocal_db: Optional[float] = None,
                       treble_db: Optional[float] = None, bpm_automix: Optional[bool] = None):
        changed = False
        if punch_enabled is not None and bool(punch_enabled) != self._punch_enabled:
            self._punch_enabled = bool(punch_enabled)
            changed = True
        if karaoke_enabled is not None and bool(karaoke_enabled) != self._karaoke_enabled:
            self._karaoke_enabled = bool(karaoke_enabled)
            changed = True
        if skip_silence_enabled is not None and bool(skip_silence_enabled) != self._skip_silence_enabled:
            self._skip_silence_enabled = bool(skip_silence_enabled)
            changed = True
        if spatial_enabled is not None and bool(spatial_enabled) != self._spatial_enabled:
            self._spatial_enabled = bool(spatial_enabled)
            changed = True
        if bass_db is not None and abs(float(bass_db) - self._bass_db) > 0.05:
            self._bass_db = max(-12.0, min(12.0, float(bass_db)))
            changed = True
        if vocal_db is not None and abs(float(vocal_db) - self._vocal_db) > 0.05:
            self._vocal_db = max(-12.0, min(12.0, float(vocal_db)))
            changed = True
        if treble_db is not None and abs(float(treble_db) - self._treble_db) > 0.05:
            self._treble_db = max(-12.0, min(12.0, float(treble_db)))
            changed = True
        if bpm_automix is not None:
            self._bpm_automix = bool(bpm_automix)

        if changed:
            self._eq_gen += 1
            self._gapless_preloaded_song_id = None
            self._gapless_preloaded_path = ""
            if self._source_kind == "library" and self.get_current_song():
                self._eq_debounce.start()

    def set_infinite_online_radio(self, enabled: bool):
        self._infinite_online_radio = bool(enabled)

    def is_infinite_online_radio(self) -> bool:
        return self._infinite_online_radio

    def set_equalizer(self, enabled: bool, gains: List[int]):
        clean_gains = [max(-12, min(12, int(g))) for g in (gains or [0] * 10)]
        if len(clean_gains) < 10:
            clean_gains.extend([0] * (10 - len(clean_gains)))
        clean_gains = clean_gains[:10]

        changed = (bool(enabled) != self._eq_enabled) or (clean_gains != self._eq_gains)
        self._eq_enabled = bool(enabled)
        self._eq_gains = clean_gains
        if not changed:
            return

        self._eq_gen += 1
        self._gapless_preloaded_song_id = None
        self._gapless_preloaded_path = ""
        if self._source_kind == "library" and self.get_current_song():
            self._eq_debounce.start()

    def _dsp_signature_str(self) -> str:
        eq_s = ",".join(map(str, self._eq_gains)) if self._eq_enabled else "off"
        return (
            f"eq={eq_s}|p={int(self._punch_enabled)}|k={int(self._karaoke_enabled)}"
            f"|ss={int(self._skip_silence_enabled)}|sp={int(self._spatial_enabled)}"
            f"|b={self._bass_db:.1f}|v={self._vocal_db:.1f}|t={self._treble_db:.1f}"
        )

    def _build_ffmpeg_filter_graph(self, gains: List[int]) -> Tuple[bool, str]:
        """
        (uses_filter_complex, filter_spec) döndürür.
        Spotify Punch aktifken 3-bant Multi-Band Compressor (Sub 20-220Hz, Mid 220-3600Hz, Air 3.6-20kHz)
        + -2.0 dB headroom + True-Peak Brickwall Limiter uygular.
        """
        pre_parts: List[str] = []
        has_boost = (
            self._punch_enabled
            or (self._eq_enabled and any(g > 0 for g in gains))
            or self._bass_db > 0.1 or self._vocal_db > 0.1 or self._treble_db > 0.1
        )
        if has_boost:
            pre_parts.append("volume=-2.0dB")

        if self._eq_enabled:
            for freq, g in zip(EQ_FREQS, gains):
                if g != 0:
                    pre_parts.append(f"equalizer=f={freq}:t=o:w=1.0:g={g}")

        if abs(self._bass_db) > 0.1:
            pre_parts.append(f"equalizer=f=95:t=o:w=1.4:g={self._bass_db:.1f}")
        if abs(self._vocal_db) > 0.1:
            pre_parts.append(f"equalizer=f=1200:t=o:w=1.5:g={self._vocal_db:.1f}")
        if abs(self._treble_db) > 0.1:
            pre_parts.append(f"equalizer=f=8500:t=o:w=1.6:g={self._treble_db:.1f}")

        if self._karaoke_enabled:
            pre_parts.append("equalizer=f=1120:t=h:w=3250:g=-10.5")

        if self._spatial_enabled:
            pre_parts.append("stereotools=mlev=1.0:slev=1.28")

        if self._skip_silence_enabled:
            pre_parts.append("silenceremove=start_periods=1:start_duration=0.15:start_threshold=-46dB")

        pre_chain = ",".join(pre_parts) if pre_parts else "anull"

        if self._punch_enabled:
            fc = (
                f"[0:a]{pre_chain},asplit=3[b1][b2][b3];"
                "[b1]lowpass=f=220,compand=attacks=0.01:decays=0.14:points=-80/-80|-28/-20|-12/-7|0/-1.5[o1];"
                "[b2]bandpass=f=1910:w=3380:t=h,compand=attacks=0.008:decays=0.10:points=-80/-80|-28/-22|-12/-8|0/-1.8[o2];"
                "[b3]highpass=f=3600,compand=attacks=0.005:decays=0.08:points=-80/-80|-30/-22|-12/-7|0/-1.5[o3];"
                "[o1][o2][o3]amix=inputs=3:normalize=0,alimiter=limit=0.97:level=false"
            )
            return True, fc

        return False, f"{pre_chain},alimiter=limit=0.97:level=false"

    def _build_ffmpeg_eq_filter(self, gains: List[int]) -> str:
        _, spec = self._build_ffmpeg_filter_graph(gains)
        return spec

    def _eq_cached_wav_path(self, file_path: str, gains: List[int]) -> Path:
        try:
            st = os.stat(file_path)
            sig = f"{file_path}|{st.st_size}|{int(st.st_mtime)}|{self._dsp_signature_str()}"
        except Exception:
            sig = f"{file_path}|{self._dsp_signature_str()}"
        digest = hashlib.sha1(sig.encode("utf-8", errors="ignore")).hexdigest()[:16]
        return self._eq_cache_dir / f"eq_{digest}.wav"

    def _render_eq_wav_sync(self, file_path: str, gains: List[int]) -> Optional[str]:
        try:
            self._eq_cache_dir.mkdir(parents=True, exist_ok=True)
            out_wav = self._eq_cached_wav_path(file_path, gains)
            if out_wav.exists() and out_wav.stat().st_size > 1024:
                return str(out_wav)

            from audio_analyzer import get_ffmpeg_exe
            exe = get_ffmpeg_exe()
            is_fc, filter_spec = self._build_ffmpeg_filter_graph(gains)
            tmp_wav = out_wav.with_suffix(".tmp.wav")
            cmd = [
                exe, "-nostdin", "-y", "-hide_banner", "-loglevel", "error",
                "-i", file_path,
                "-vn",
                ("-filter_complex" if is_fc else "-af"), filter_spec,
                "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
                str(tmp_wav)
            ]
            kwargs: Dict[str, Any] = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "timeout": 30}
            if sys.platform == "win32":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

            res = subprocess.run(cmd, **kwargs)
            if res.returncode == 0 and tmp_wav.exists() and tmp_wav.stat().st_size > 1024:
                tmp_wav.replace(out_wav)
                if out_wav not in self._eq_recent_files:
                    if len(self._eq_recent_files) >= self._eq_recent_files.maxlen:
                        oldest = self._eq_recent_files.popleft()
                        try:
                            if oldest.exists():
                                oldest.unlink()
                        except Exception:
                            pass
                    self._eq_recent_files.append(out_wav)
                return str(out_wav)
            else:
                try:
                    if tmp_wav.exists():
                        tmp_wav.unlink()
                except Exception:
                    pass
        except Exception:
            pass
        return None

    def _schedule_async_eq_render(self, song: Dict[str, Any]):
        file_path = song.get("file_path", "")
        if not file_path or not os.path.exists(file_path):
            return
        gen = self._eq_gen
        gains = list(self._eq_gains)
        song_id = song.get("id")

        def _worker():
            wav_path = self._render_eq_wav_sync(file_path, gains)
            if wav_path:
                self._eq_ready_internal.emit(gen, song_id, wav_path)

        threading.Thread(target=_worker, daemon=True).start()

    def _trigger_live_eq_hotswap(self):
        curr = self.get_current_song()
        if not curr or self._source_kind != "library":
            return
        orig_path = curr.get("file_path", "")
        if not orig_path or not os.path.exists(orig_path):
            return

        if not self.is_eq_active():
            # Doğrudan orijinal dosyaya kesintisiz dön
            self._hotswap_active_source(orig_path)
            return

        cached = self._eq_cached_wav_path(orig_path, self._eq_gains)
        if cached.exists() and cached.stat().st_size > 1024:
            self._hotswap_active_source(str(cached))
        else:
            self._schedule_async_eq_render(curr)

    def _on_eq_wav_ready(self, gen: int, song_id: Any, wav_path: str):
        if gen != self._eq_gen or not self.is_eq_active():
            return
        curr = self.get_current_song()
        if not curr or curr.get("id") != song_id or self._source_kind != "library":
            return
        if os.path.exists(wav_path):
            self._hotswap_active_source(wav_path)

    def _hotswap_active_source(self, target_file_path: str):
        """Çalan şarkıyı milisaniye kaybı ve sessizlik olmadan yeni DSP kaynağına geçirir."""
        curr_url = self.media_player.source().toLocalFile()
        try:
            if curr_url and Path(curr_url).resolve() == Path(target_file_path).resolve():
                return
        except Exception:
            pass

        if self._is_crossfading:
            return

        was_playing = self.is_playing()
        pos_ms = max(0, self.get_position())

        self._suppress_end_for.add(self._inactive_player)
        self._inactive_output.setVolume(0.0)
        self._inactive_player.stop()
        self._suppress_end_for.discard(self._inactive_player)

        self._inactive_player.setPlaybackRate(self._playback_rate)
        self._inactive_player.setSource(QUrl.fromLocalFile(target_file_path))

        if not was_playing:
            self._swap_decks()
            if pos_ms > 0:
                QTimer.singleShot(40, lambda p=pos_ms: self.media_player.setPosition(p))
            self._apply_volume(1.0)
            self._suppress_end_for.add(self._inactive_player)
            self._inactive_player.stop()
            self._suppress_end_for.discard(self._inactive_player)
            return

        # Arka deck'i başlat, aynı konuma sar ve 60ms mikro geçişle değiştir
        self._is_eq_swapping = True
        self._inactive_player.play()
        if pos_ms > 0:
            self._inactive_player.setPosition(pos_ms)

        def _finish_swap(expected_pos=pos_ms):
            if not self._is_eq_swapping:
                return
            self._is_eq_swapping = False
            # İnce konum senkronu
            live_pos = self.media_player.position()
            if live_pos > 0 and abs(self._inactive_player.position() - live_pos) > 90:
                self._inactive_player.setPosition(live_pos)
            old_player = self.media_player
            old_output = self.audio_output
            self._swap_decks()
            self._apply_volume(1.0)
            old_output.setVolume(0.0)
            self._suppress_end_for.add(old_player)
            old_player.stop()
            self._suppress_end_for.discard(old_player)

        QTimer.singleShot(85, _finish_swap)

    # ---------------------------------------------------------
    # Çalma Listesi & Kuyruk Yönetimi
    # ---------------------------------------------------------
    def set_playlist(self, songs: List[Dict[str, Any]], start_song_id: Optional[int] = None):
        """Aktif çalma listesini günceller. Çalan şarkıyı KESİNLİKLE durdurmaz."""
        self._playlist = list(songs)
        if not self._playlist:
            self._play_order = []
            self._current_index = -1
            return

        if start_song_id is not None:
            found_idx = next(
                (i for i, s in enumerate(self._playlist) if s.get("id") == start_song_id),
                0
            )
            self._current_index = found_idx
        elif self._current_index >= len(self._playlist) or self._current_index < 0:
            self._current_index = 0

        # Önce _current_index belirlendiği için karıştırmada seçilen şarkı ilk sıraya yerleşir
        self._rebuild_play_order()

        if start_song_id is not None and not self.is_playing() and not self.is_paused():
            self._load_current_track(auto_play=False)

    def is_paused(self) -> bool:
        return self.media_player.playbackState() == QMediaPlayer.PlaybackState.PausedState

    def get_playlist(self) -> List[Dict[str, Any]]:
        return list(self._playlist)

    def _rebuild_play_order(self):
        count = len(self._playlist)
        if count == 0:
            self._play_order = []
            return

        if self._shuffle_enabled:
            indices = list(range(count))
            if 0 <= self._current_index < count:
                indices.remove(self._current_index)
                random.shuffle(indices)
                self._play_order = [self._current_index] + indices
            else:
                random.shuffle(indices)
                self._play_order = indices
        else:
            self._play_order = list(range(count))

    def add_to_queue(self, song: Dict[str, Any], play_next: bool = False):
        if play_next:
            self._user_queue.insert(0, song)
        else:
            self._user_queue.append(song)
        self._gapless_preloaded_song_id = None
        self.queue_changed.emit()

    def move_queue_item(self, from_idx: int, to_idx: int):
        if 0 <= from_idx < len(self._user_queue) and 0 <= to_idx < len(self._user_queue):
            item = self._user_queue.pop(from_idx)
            self._user_queue.insert(to_idx, item)
            self._gapless_preloaded_song_id = None
            self.queue_changed.emit()

    def get_queue(self) -> List[Dict[str, Any]]:
        return list(self._user_queue)

    def clear_queue(self):
        self._user_queue.clear()
        self._gapless_preloaded_song_id = None
        self.queue_changed.emit()

    def remove_from_queue(self, index: int):
        if 0 <= index < len(self._user_queue):
            self._user_queue.pop(index)
            self._gapless_preloaded_song_id = None
            self.queue_changed.emit()

    def play_queue_index(self, index: int):
        if 0 <= index < len(self._user_queue):
            next_song = self._user_queue.pop(index)
            self.queue_changed.emit()
            for idx, s in enumerate(self._playlist):
                if s.get("id") == next_song.get("id"):
                    self._current_index = idx
                    self._load_current_track(auto_play=True)
                    return
            self._playlist.insert(self._current_index + 1, next_song)
            self._current_index += 1
            self._load_current_track(auto_play=True)

    def move_in_queue(self, from_idx: int, to_idx: int):
        self.move_queue_item(from_idx, to_idx)

    def play_song_by_id(self, song_id: int):
        for idx, s in enumerate(self._playlist):
            if s.get("id") == song_id:
                self._current_index = idx
                if self._shuffle_enabled:
                    self._rebuild_play_order()
                self._load_current_track(auto_play=True)
                return

    def play_stream_url(self, stream_url: str, metadata: Dict[str, Any]):
        """Çevrim içi doğrudan ses akışını (YouTube / Radyo) çalar."""
        self._cancel_crossfade(stop_inactive=True)
        self._source_kind = "stream"
        self._current_stream_meta = dict(metadata) if metadata else {"title": "Canlı Akış", "artist": "Pikap"}
        self._normalize_gain = 1.0
        self._apply_volume(1.0)
        url = QUrl(stream_url) if stream_url.startswith("http") else QUrl.fromLocalFile(stream_url)
        self.media_player.setSource(url)
        self.song_changed.emit(self._current_stream_meta)
        self.media_player.play()
        self.playback_state_changed.emit(True)

    def get_current_song(self) -> Optional[Dict[str, Any]]:
        if self._source_kind == "stream" and self._current_stream_meta is not None:
            return self._current_stream_meta
        if 0 <= self._current_index < len(self._playlist):
            return self._playlist[self._current_index]
        return None

    def set_autoplay(self, enabled: bool):
        self._autoplay_enabled = bool(enabled)

    def is_autoplay_enabled(self) -> bool:
        return self._autoplay_enabled

    def set_smart_autoplay(self, enabled: bool):
        self._smart_autoplay = bool(enabled)

    def set_normalize_enabled(self, enabled: bool):
        self._normalize_enabled = bool(enabled)
        curr = self.get_current_song()
        if self._source_kind == "library" and curr and curr.get("file_path"):
            self._normalize_gain = self._calculate_normalization_gain(curr["file_path"])
        else:
            self._normalize_gain = 1.0
        self._apply_volume(1.0)

    def _calculate_normalization_gain(self, file_path: str) -> float:
        if not self._normalize_enabled or not file_path or not os.path.exists(file_path):
            return 1.0
        try:
            from mutagen import File
            audio = File(file_path)
            if audio and audio.tags:
                gain_str = None
                for key in ["REPLAYGAIN_TRACK_GAIN", "replaygain_track_gain", "RVA2", "replaygain_album_gain"]:
                    if key in audio.tags:
                        val = audio.tags[key]
                        gain_str = str(val[0]) if isinstance(val, list) else str(val)
                        break
                if gain_str:
                    clean_str = gain_str.replace("dB", "").replace("db", "").strip()
                    db = float(clean_str)
                    gain = 10.0 ** (db / 20.0)
                    return max(0.2, min(1.6, gain))
        except Exception:
            pass
        return 0.92

    def set_database(self, db):
        self._db = db

    def score_song_similarity(self, song: Dict[str, Any], current: Optional[Dict[str, Any]]) -> float:
        return self._score_song(song, current)

    def _score_song(self, song: Dict[str, Any], current: Optional[Dict[str, Any]]) -> float:
        if not current:
            return random.random()

        score = 0.0
        song_id = song.get("id", -1)
        curr_id = current.get("id", -1)

        if song_id in self._recently_played_ids:
            pos = list(self._recently_played_ids).index(song_id)
            score -= (20 - pos) * 0.5

        if self._db is not None and curr_id != -1 and song_id != -1:
            try:
                if not self._analyses_cache:
                    self._analyses_cache = self._db.get_all_song_analyses()
                ca = self._analyses_cache.get(curr_id)
                sa = self._analyses_cache.get(song_id)
                if ca and sa and ca.get("bpm") is not None and sa.get("bpm") is not None:
                    from mood_engine import compute_audio_distance
                    dist = compute_audio_distance(ca, sa)
                    score += max(0.0, 12.0 - dist * 4.5)
                    if self._bpm_automix and float(ca["bpm"]) > 0 and float(sa["bpm"]) > 0:
                        b1, b2 = float(ca["bpm"]), float(sa["bpm"])
                        ratio = min(abs(b1 - b2) / b1, abs(b1 - b2 * 2.0) / b1, abs(b1 * 2.0 - b2) / (b1 * 2.0))
                        if ratio <= 0.08:
                            score += 9.0
                        elif ratio <= 0.16:
                            score += 4.0
            except Exception:
                pass

        if song.get("artist") and current.get("artist"):
            if song["artist"].lower() == current["artist"].lower():
                score += 10.0
            elif any(w in current["artist"].lower() for w in song["artist"].lower().split() if len(w) > 3):
                score += 4.0

        if song.get("album") and current.get("album"):
            if song["album"].lower() == current["album"].lower():
                score += 7.0

        if song.get("genre") and current.get("genre"):
            if song["genre"].lower() == current["genre"].lower():
                score += 5.0

        score += random.uniform(0, 2.0)
        return score

    def _get_smart_next_song_index(self) -> int:
        if not self._playlist or len(self._playlist) <= 1:
            return 0

        current = self.get_current_song()
        if current and current.get("id") is not None:
            self._recently_played_ids.append(current["id"])

        candidates = [
            (i, self._score_song(s, current))
            for i, s in enumerate(self._playlist)
            if i != self._current_index
        ]
        if not candidates:
            return 0

        candidates.sort(key=lambda x: x[1], reverse=True)
        top_k = candidates[:min(5, len(candidates))]
        return random.choice(top_k)[0]

    def _resolve_initial_play_path(self, song: Dict[str, Any]) -> Tuple[str, bool]:
        """Şarkı yüklenirken EQ önbelleğinde hazır WAV varsa onu, yoksa orijinali döndürür (ve arka planda üretir)."""
        orig = song.get("file_path", "")
        if not self.is_eq_active():
            return orig, False
        cached = self._eq_cached_wav_path(orig, self._eq_gains)
        if cached.exists() and cached.stat().st_size > 1024:
            return str(cached), True
        return orig, False

    def _load_current_track(self, auto_play: bool = True):
        self._cancel_crossfade(stop_inactive=True)
        self._source_kind = "library"
        self._current_stream_meta = None

        song = self.get_current_song()
        if not song:
            return

        file_path = song.get("file_path", "")
        if not file_path or not os.path.exists(file_path):
            self.error_occurred.emit(
                f"Dosya bulunamadı veya taşınmış: {Path(file_path).name if file_path else ''}",
                song
            )
            return

        if self._normalize_enabled:
            self._normalize_gain = self._calculate_normalization_gain(file_path)
        else:
            self._normalize_gain = 1.0

        play_path, used_eq_cache = self._resolve_initial_play_path(song)
        self._active_trim_start_ms = 0
        self._active_trim_end_ms = 0
        self._pending_trim_seek_ms = 0
        self._trim_outro_triggered = False
        if self._db is not None and song.get("id"):
            try:
                s_ms, e_ms = self._db.get_track_trim(int(song["id"]))
                self._active_trim_start_ms = s_ms
                self._active_trim_end_ms = e_ms
                if s_ms > 0:
                    self._pending_trim_seek_ms = s_ms
            except Exception:
                pass

        self.media_player.setPlaybackRate(self._playback_rate)
        self.media_player.setSource(QUrl.fromLocalFile(play_path))

        song_id = song.get("id")
        if song_id is not None and auto_play:
            self._recently_played_ids.append(song_id)

        self.song_changed.emit(song)

        if auto_play:
            self._start_anti_pop_fade_in()
            self.media_player.play()
            if self.ambience is not None:
                self.ambience.set_music_playing(True)
            self.playback_state_changed.emit(True)
        else:
            self._apply_volume(1.0)

        if self.is_eq_active() and not used_eq_cache:
            self._schedule_async_eq_render(song)

    # ---------------------------------------------------------
    # Gerçek Çift Deck Crossfade & Gapless Geçiş Motoru
    # ---------------------------------------------------------
    def _peek_sequential_next(self) -> Optional[Dict[str, Any]]:
        """Kuyruğu veya indeksi değiştirmeden sıradaki parçayı tahmin eder (gapless preload için)."""
        if self._source_kind == "stream":
            return None
        if self._user_queue:
            return self._user_queue[0]
        if not self._playlist or self._repeat_mode == RepeatMode.ONE:
            return None
        if self._shuffle_enabled and self._play_order:
            try:
                pos = self._play_order.index(self._current_index)
                if pos + 1 < len(self._play_order):
                    return self._playlist[self._play_order[pos + 1]]
                if self._repeat_mode == RepeatMode.ALL:
                    return self._playlist[self._play_order[0]]
            except ValueError:
                pass
            return None
        else:
            nxt = self._current_index + 1
            if nxt < len(self._playlist):
                return self._playlist[nxt]
            if self._repeat_mode == RepeatMode.ALL:
                return self._playlist[0]
            return None

    def _preload_gapless_if_needed(self):
        cand = self._peek_sequential_next()
        if not cand:
            return
        cid = cand.get("id") or cand.get("file_path")
        if cid == self._gapless_preloaded_song_id:
            return
        fp = cand.get("file_path", "")
        if not fp or not os.path.exists(fp):
            return

        play_path, used_eq = self._resolve_initial_play_path(cand)
        if self.is_eq_active() and not used_eq:
            # Sıradaki parçanın EQ dosyasını da önceden hazırla
            threading.Thread(
                target=self._render_eq_wav_sync,
                args=(fp, list(self._eq_gains)),
                daemon=True
            ).start()

        self._inactive_output.setVolume(0.0)
        self._inactive_player.setPlaybackRate(self._playback_rate)
        self._inactive_player.setSource(QUrl.fromLocalFile(play_path))
        self._gapless_preloaded_song_id = cid
        self._gapless_preloaded_path = play_path

    def _commit_next_song_index(self) -> Optional[Dict[str, Any]]:
        """Sıradaki şarkıyı seçip _current_index / _user_queue durumunu ilerletir."""
        if self._user_queue:
            next_song = self._user_queue.pop(0)
            self.queue_changed.emit()
            for idx, s in enumerate(self._playlist):
                if s.get("id") == next_song.get("id"):
                    self._current_index = idx
                    return self._playlist[idx]
            self._playlist.insert(self._current_index + 1, next_song)
            self._current_index += 1
            return next_song

        if not self._playlist:
            return None

        if self._shuffle_enabled and self._play_order:
            try:
                curr_order_pos = self._play_order.index(self._current_index)
                next_order_pos = curr_order_pos + 1
                if next_order_pos < len(self._play_order):
                    self._current_index = self._play_order[next_order_pos]
                elif self._repeat_mode == RepeatMode.ALL:
                    self._current_index = self._play_order[0]
                elif self._autoplay_enabled and len(self._play_order) > 1:
                    choices = [i for i in self._play_order if i != self._current_index]
                    self._current_index = random.choice(choices) if choices else self._play_order[0]
                else:
                    return None
            except ValueError:
                self._current_index = self._play_order[0]
        else:
            next_idx = self._current_index + 1
            if next_idx < len(self._playlist):
                self._current_index = next_idx
            elif self._repeat_mode == RepeatMode.ALL:
                self._current_index = 0
            elif self._autoplay_enabled and self._playlist:
                if self._smart_autoplay:
                    self._current_index = self._get_smart_next_song_index()
                elif len(self._playlist) > 1:
                    choices = [i for i in range(len(self._playlist)) if i != self._current_index]
                    self._current_index = random.choice(choices)
                else:
                    self._current_index = 0
            else:
                return None

        return self.get_current_song()

    def _start_dual_deck_crossfade(self, fade_ms: int):
        next_song = self._commit_next_song_index()
        if not next_song:
            return
        fp = next_song.get("file_path", "")
        if not fp or not os.path.exists(fp):
            self._load_current_track(auto_play=True)
            return

        self._source_kind = "library"
        self._current_stream_meta = None

        outgoing_player = self.media_player
        outgoing_output = self.audio_output
        outgoing_norm = self._normalize_gain

        new_norm = self._calculate_normalization_gain(fp) if self._normalize_enabled else 1.0
        play_path, used_eq = self._resolve_initial_play_path(next_song)

        # Deck'leri değiştir: yeni şarkı ana (aktif) deck olur, eski şarkı arka planda sönümlenir
        self._swap_decks()
        self._normalize_gain = new_norm
        self._gapless_preloaded_song_id = None
        self._gapless_preloaded_path = ""

        self.audio_output.setVolume(0.0)
        self.media_player.setPlaybackRate(self._playback_rate)
        cur_loaded = self.media_player.source().toLocalFile()
        try:
            same_preloaded = bool(cur_loaded and Path(cur_loaded).resolve() == Path(play_path).resolve())
        except Exception:
            same_preloaded = False
        if not same_preloaded:
            self.media_player.setSource(QUrl.fromLocalFile(play_path))

        self._is_crossfading = True
        self._xfade_outgoing_player = outgoing_player
        self._xfade_outgoing_output = outgoing_output
        self._xfade_Outgoing_gain = outgoing_norm
        self._xfade_step_idx = 0
        self._xfade_total_steps = max(6, int(fade_ms // 40))

        sid = next_song.get("id")
        if sid is not None:
            self._recently_played_ids.append(sid)

        self.media_player.play()
        self.song_changed.emit(next_song)
        self.playback_state_changed.emit(True)
        self._xfade_timer.start()

        if self.is_eq_active() and not used_eq:
            self._schedule_async_eq_render(next_song)

    def _on_xfade_tick(self):
        if not self._is_crossfading:
            self._xfade_timer.stop()
            return

        self._xfade_step_idx += 1
        t = min(1.0, self._xfade_step_idx / float(max(1, self._xfade_total_steps)))

        # Eş-güçlü (equal-power) sin/cos çapraz geçiş eğrisi
        in_factor = math.sin(t * math.pi * 0.5)
        out_factor = math.cos(t * math.pi * 0.5)

        self._apply_volume(in_factor, target_output=self.audio_output)
        if self._xfade_outgoing_output is not None:
            self._apply_volume(
                out_factor,
                target_output=self._xfade_outgoing_output,
                norm_gain=self._xfade_Outgoing_gain
            )

        if t >= 1.0:
            self._xfade_timer.stop()
            self._is_crossfading = False
            if self._xfade_outgoing_player is not None:
                self._suppress_end_for.add(self._xfade_outgoing_player)
                if self._xfade_outgoing_output is not None:
                    self._xfade_outgoing_output.setVolume(0.0)
                self._xfade_outgoing_player.stop()
                self._suppress_end_for.discard(self._xfade_outgoing_player)
            self._xfade_outgoing_player = None
            self._xfade_outgoing_output = None
            self._apply_volume(1.0)

    def _try_gapless_handover(self) -> bool:
        """EndOfMedia anında önceden yüklenmiş sıradaki parça hazırsa 0 ms boşluksuz devreder."""
        if self._crossfade_sec > 0 or self._gapless_preloaded_song_id is None:
            return False
        next_song = self._commit_next_song_index()
        if not next_song:
            return False
        cid = next_song.get("id") or next_song.get("file_path")
        if cid != self._gapless_preloaded_song_id:
            # Beklenmeyen sıra değişimi: normal yüklemeye düş
            self._load_current_track(auto_play=True)
            return True

        old_player = self.media_player
        old_output = self.audio_output
        fp = next_song.get("file_path", "")
        self._normalize_gain = self._calculate_normalization_gain(fp) if self._normalize_enabled else 1.0

        self._swap_decks()
        self._gapless_preloaded_song_id = None
        self._gapless_preloaded_path = ""
        self._apply_volume(1.0)
        self.media_player.setPlaybackRate(self._playback_rate)
        self.media_player.play()

        old_output.setVolume(0.0)
        self._suppress_end_for.add(old_player)
        old_player.stop()
        self._suppress_end_for.discard(old_player)

        sid = next_song.get("id")
        if sid is not None:
            self._recently_played_ids.append(sid)

        self.song_changed.emit(next_song)
        self.playback_state_changed.emit(True)
        return True

    # ---------------------------------------------------------
    # 30 ms Anti-Pop Başlatma & 120 ms Yumuşak Duraklat / Devam Et
    # ---------------------------------------------------------
    def _start_anti_pop_fade_in(self):
        self._soft_fade_timer.stop()
        if self._is_muted:
            self._apply_volume(1.0)
            return
        self._soft_fade_mode = "antipop"
        self._soft_fade_step = 0
        self._soft_fade_steps = 3  # 3 x 10ms = 30ms
        self._apply_volume(0.05)
        self._soft_fade_timer.setInterval(10)
        self._soft_fade_timer.start()

    def _start_soft_resume_fade(self):
        self._soft_fade_timer.stop()
        if self._is_muted:
            self._apply_volume(1.0)
            return
        self._soft_fade_mode = "in"
        self._soft_fade_step = 0
        self._soft_fade_steps = 8  # 8 x 15ms = 120ms
        self._apply_volume(0.05)
        self._soft_fade_timer.setInterval(15)
        self._soft_fade_timer.start()

    def _on_soft_fade_tick(self):
        self._soft_fade_step += 1
        t = min(1.0, self._soft_fade_step / float(max(1, self._soft_fade_steps)))
        if self._soft_fade_mode in ("in", "antipop"):
            self._apply_volume(t)
            if t >= 1.0:
                self._soft_fade_timer.stop()
                self._soft_fade_mode = ""
        elif self._soft_fade_mode == "pause":
            self._apply_volume(1.0 - t)
            if t >= 1.0:
                self._soft_fade_timer.stop()
                self._soft_fade_mode = ""
                self.media_player.pause()
                self._apply_volume(1.0)
                if self.ambience is not None:
                    self.ambience.set_music_playing(False)
                self.playback_state_changed.emit(False)

    # ---------------------------------------------------------
    # Temel Kontroller
    # ---------------------------------------------------------
    def play(self):
        self._soft_fade_timer.stop()
        if self._source_kind == "library" and self._current_index == -1 and self._playlist:
            self._current_index = 0
            self._load_current_track(auto_play=True)
            return

        if self.media_player.source().isEmpty():
            self._load_current_track(auto_play=True)
        else:
            self._start_soft_resume_fade()
            self.media_player.play()
            if self.ambience is not None:
                self.ambience.set_music_playing(True)
            self.playback_state_changed.emit(True)

    def pause(self):
        self._cancel_crossfade(stop_inactive=True)
        if not self.is_playing():
            self.media_player.pause()
            if self.ambience is not None:
                self.ambience.set_music_playing(False)
            self.playback_state_changed.emit(False)
            return
        if self._is_muted:
            self.media_player.pause()
            if self.ambience is not None:
                self.ambience.set_music_playing(False)
            self.playback_state_changed.emit(False)
            return
        # 120 ms yumuşak duraklatma (Soft Pause Fade)
        self._soft_fade_timer.stop()
        self._soft_fade_mode = "pause"
        self._soft_fade_step = 0
        self._soft_fade_steps = 8  # 8 x 15ms = 120ms
        self._soft_fade_timer.setInterval(15)
        self._soft_fade_timer.start()

    def toggle_play_pause(self):
        if self._soft_fade_mode == "pause":
            self._soft_fade_timer.stop()
            self._soft_fade_mode = ""
            self._start_soft_resume_fade()
            self.playback_state_changed.emit(True)
            return
        if self.is_playing():
            self.pause()
        else:
            self.play()

    def stop(self):
        self._soft_fade_timer.stop()
        self._soft_fade_mode = ""
        self._cancel_crossfade(stop_inactive=True)
        self.media_player.stop()
        if self.ambience is not None:
            self.ambience.set_music_playing(False)
        self.playback_state_changed.emit(False)

    def is_playing(self) -> bool:
        return self.media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def next_track(self):
        if self._source_kind == "stream":
            return
        self._soft_fade_timer.stop()
        self._soft_fade_mode = ""
        self._cancel_crossfade(stop_inactive=True)

        if self._repeat_mode == RepeatMode.ONE and not self._user_queue:
            self.seek(self._active_trim_start_ms or 0)
            self.play()
            return

        prev_song = self.get_current_song()
        next_song = self._commit_next_song_index()
        if not next_song:
            if self._infinite_online_radio and prev_song:
                self.infinite_radio_needed.emit(prev_song)
                return
            self.stop()
            return
        self._load_current_track(auto_play=True)

    def previous_track(self):
        if self._source_kind == "stream":
            return
        self._cancel_crossfade(stop_inactive=True)

        if self.media_player.position() > 3000:
            self.seek(0)
            return

        if not self._playlist:
            return

        if self._shuffle_enabled and self._play_order:
            try:
                curr_order_pos = self._play_order.index(self._current_index)
                prev_order_pos = curr_order_pos - 1
                if prev_order_pos >= 0:
                    self._current_index = self._play_order[prev_order_pos]
                elif self._repeat_mode == RepeatMode.ALL:
                    self._current_index = self._play_order[-1]
                else:
                    self.seek(0)
                    return
            except ValueError:
                self._current_index = self._play_order[0]
        else:
            prev_idx = self._current_index - 1
            if prev_idx >= 0:
                self._current_index = prev_idx
            elif self._repeat_mode == RepeatMode.ALL:
                self._current_index = len(self._playlist) - 1
            else:
                self.seek(0)
                return

        self._load_current_track(auto_play=True)

    def seek(self, position_ms: int):
        if self._is_crossfading:
            self._cancel_crossfade(stop_inactive=True)
        else:
            self._apply_volume(1.0)
        self.media_player.setPosition(max(0, position_ms))

    def seek_relative(self, seconds: int):
        new_pos = self.media_player.position() + (seconds * 1000)
        self.seek(max(0, min(new_pos, self.media_player.duration())))

    # ---------------------------------------------------------
    # Karıştırma, Tekrar ve Logaritmik Ses
    # ---------------------------------------------------------
    def toggle_shuffle(self):
        self._shuffle_enabled = not self._shuffle_enabled
        self._rebuild_play_order()
        self._gapless_preloaded_song_id = None
        self.shuffle_changed.emit(self._shuffle_enabled)

    def cycle_repeat_mode(self) -> RepeatMode:
        if self._repeat_mode == RepeatMode.OFF:
            self._repeat_mode = RepeatMode.ALL
        elif self._repeat_mode == RepeatMode.ALL:
            self._repeat_mode = RepeatMode.ONE
        else:
            self._repeat_mode = RepeatMode.OFF

        self._gapless_preloaded_song_id = None
        self.repeat_mode_changed.emit(self._repeat_mode.value)
        return self._repeat_mode

    def set_repeat_mode(self, mode: RepeatMode):
        self._repeat_mode = mode
        self._gapless_preloaded_song_id = None
        self.repeat_mode_changed.emit(self._repeat_mode.value)

    def set_volume(self, volume: int):
        self._volume = max(0, min(100, int(volume)))
        if not self._is_crossfading:
            self._apply_volume(1.0)
        self.volume_changed.emit(self._volume)

    def get_volume(self) -> int:
        return self._volume

    def get_position(self) -> int:
        return int(self.media_player.position())

    def get_duration(self) -> int:
        return int(self.media_player.duration())

    def change_volume_relative(self, delta: int):
        self.set_volume(self._volume + delta)

    def set_muted(self, muted: bool):
        self._is_muted = bool(muted)
        if self._is_muted:
            self._output_a.setVolume(0.0)
            self._output_b.setVolume(0.0)
        elif not self._is_crossfading:
            self._apply_volume(1.0)

    def is_muted(self) -> bool:
        return self._is_muted

    def set_crossfade(self, seconds: int):
        self._crossfade_sec = max(0, min(12, int(seconds)))

    # ---------------------------------------------------------
    # Çalma Hızı (0.5x - 2.0x), A-B Tekrarı & Ses Çıkış Cihazı
    # ---------------------------------------------------------
    def set_playback_rate(self, rate: float):
        rate = max(0.5, min(2.0, float(rate)))
        self._playback_rate = rate
        self._player_a.setPlaybackRate(rate)
        self._player_b.setPlaybackRate(rate)
        self.playback_rate_changed.emit(rate)

    def get_playback_rate(self) -> float:
        return self._playback_rate

    def toggle_ab_point(self):
        pos = self.media_player.position()
        if self._ab_start_ms is None:
            self._ab_start_ms = pos
            self._ab_end_ms = None
        elif self._ab_end_ms is None:
            if pos > self._ab_start_ms + 300:
                self._ab_end_ms = pos
                self.seek(self._ab_start_ms)
            else:
                self._ab_start_ms = None
        else:
            self._ab_start_ms = None
            self._ab_end_ms = None
        self.ab_loop_changed.emit(self._ab_start_ms, self._ab_end_ms)

    def clear_ab_loop(self):
        self._ab_start_ms = None
        self._ab_end_ms = None
        self.ab_loop_changed.emit(None, None)

    def get_audio_output_devices(self) -> List[tuple]:
        devices = []
        for dev in QMediaDevices.audioOutputs():
            dev_id = bytes(dev.id().toBase64()).decode("ascii")
            devices.append((dev_id, dev.description()))
        return devices

    def get_current_audio_device_id(self) -> str:
        dev = self.audio_output.device()
        return bytes(dev.id().toBase64()).decode("ascii") if not dev.isNull() else ""

    def set_audio_output_device(self, device_id_b64: str) -> bool:
        for dev in QMediaDevices.audioOutputs():
            if bytes(dev.id().toBase64()).decode("ascii") == device_id_b64:
                self._output_a.setDevice(dev)
                self._output_b.setDevice(dev)
                if self.ambience is not None:
                    self.ambience.set_output_device(dev)
                self._last_device_id = device_id_b64
                self.audio_device_changed_auto.emit(device_id_b64, dev.description())
                return True
        return False

    def _on_system_audio_outputs_changed(self):
        def_dev = QMediaDevices.defaultAudioOutput()
        if def_dev.isNull():
            return
        dev_id = bytes(def_dev.id().toBase64()).decode("ascii")
        if dev_id and dev_id != self._last_device_id:
            self._last_device_id = dev_id
            if self.ambience is not None:
                self.ambience.set_output_device(def_dev)
            self.audio_device_changed_auto.emit(dev_id, def_dev.description())

    # ---------------------------------------------------------
    # Uyku Zamanlayıcısı (Sessiz mod korumalı)
    # ---------------------------------------------------------
    def start_sleep_timer(self, minutes: int):
        self._sleep_seconds_left = max(1, int(minutes) * 60)
        self._sleep_fade_factor = 1.0
        self._sleep_timer.start()
        self.sleep_timer_tick.emit(self._sleep_seconds_left)

    def cancel_sleep_timer(self):
        self._sleep_timer.stop()
        self._sleep_seconds_left = 0
        self._sleep_fade_factor = 1.0
        if not self._is_crossfading:
            self._apply_volume(1.0)
        self.sleep_timer_tick.emit(0)

    def _on_sleep_tick(self):
        self._sleep_seconds_left -= 1
        self.sleep_timer_tick.emit(self._sleep_seconds_left)

        if 0 < self._sleep_seconds_left <= 10:
            self._sleep_fade_factor = self._sleep_seconds_left / 10.0
            if not self._is_crossfading:
                self._apply_volume(1.0)

        if self._sleep_seconds_left <= 0:
            self._sleep_timer.stop()
            self._sleep_fade_factor = 1.0
            self.pause()
            self._apply_volume(1.0)
            self.sleep_timer_finished.emit()

    # ---------------------------------------------------------
    # Dahili Çift Deck Qt Olayları
    # ---------------------------------------------------------
    def _on_deck_position_changed(self, deck: QMediaPlayer, pos: int):
        if deck is not self.media_player:
            return
        duration = deck.duration()

        if self._pending_trim_seek_ms > 0 and duration > self._pending_trim_seek_ms + 500:
            target = self._pending_trim_seek_ms
            self._pending_trim_seek_ms = 0
            deck.setPosition(target)
            return

        self.position_changed.emit(pos, duration)

        # A-B Tekrarı kontrolü
        if self._ab_start_ms is not None and self._ab_end_ms is not None:
            if pos >= self._ab_end_ms:
                self.seek(self._ab_start_ms)
                return

        if self._source_kind != "library" or duration <= 6000 or not self.is_playing():
            return

        # Şarkı Bazlı Outro Kırpma (endMs) kontrolü
        if self._active_trim_end_ms > 1500 and self._active_trim_end_ms < duration - 300:
            if pos >= self._active_trim_end_ms and not self._trim_outro_triggered:
                self._trim_outro_triggered = True
                if self._crossfade_sec > 0 and self._repeat_mode != RepeatMode.ONE:
                    if self._peek_sequential_next() is not None or self._autoplay_enabled:
                        self._start_dual_deck_crossfade(min(self._crossfade_sec * 1000, 2500))
                        return
                self.next_track()
                return

        remaining = duration - pos
        # 10 sn Ön-Tamponlu Boşluksuz Geçiş (Pre-buffer next track in secondary player)
        if 150 < remaining <= 10000 and self._repeat_mode != RepeatMode.ONE:
            self._preload_gapless_if_needed()

        if self._crossfade_sec > 0:
            xfade_ms = self._crossfade_sec * 1000
            if duration > (xfade_ms + 3000) and 150 < remaining <= xfade_ms:
                if not self._is_crossfading and self._repeat_mode != RepeatMode.ONE:
                    if self._peek_sequential_next() is not None or self._autoplay_enabled:
                        self._start_dual_deck_crossfade(remaining)

    def _on_deck_duration_changed(self, deck: QMediaPlayer, duration: int):
        if deck is self.media_player:
            self.position_changed.emit(deck.position(), duration)

    def _on_deck_media_status_changed(self, deck: QMediaPlayer, status: QMediaPlayer.MediaStatus):
        if deck in self._suppress_end_for:
            return
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if deck is self._xfade_outgoing_player:
                deck.stop()
                return
            if deck is not self.media_player:
                return
            if self._repeat_mode == RepeatMode.ONE and not self._user_queue:
                self.seek(0)
                self.play()
                return
            if self._try_gapless_handover():
                return
            self.next_track()

    def _on_deck_error(self, deck: QMediaPlayer, error: QMediaPlayer.Error, error_string: str):
        if deck is not self.media_player:
            return
        song = self.get_current_song()
        self.error_occurred.emit(f"Ses çalma hatası: {error_string}", song or {})
