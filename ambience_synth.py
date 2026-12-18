"""
Pikap - Gerçek Zamanlı PCM Ambiyans Sentezleyici (Sıfır Dosya Boyutu)
Harici ses dosyası kullanmadan QAudioSink üzerinden canlı PCM üretir:
  - 'vinyl': Analog Plak Çıtırtısı (sıcak analog taban + organik mikro toz/plak çıtırtısı)
  - 'rain':  Yumuşak Yağmur (3-kutup pembe gürültü tabanlı yağmur ambiyansı)
Müzik duraklatıldığında otomatik durur, ses seviyesi 0-100 arası ayarlanabilir.
"""

import math
from typing import Optional
import numpy as np
from PySide6.QtCore import QObject, QIODevice, Qt
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices


class _SynthPCMDevice(QIODevice):
    """Gerçek zamanlı PCM üreten QIODevice (numpy vektörlü, düşük CPU)."""

    def __init__(self, sample_rate: int = 22050, parent=None):
        super().__init__(parent)
        self.sample_rate = sample_rate
        self.mode: str = "off"
        self.gain: float = 0.35
        self._rng = np.random.default_rng()

        # 3-kutup pembe gürültü durum değişkenleri (Paul Kellet filtresi)
        self._b0 = 0.0
        self._b1 = 0.0
        self._b2 = 0.0
        # Analog plak sıcak dip gürültüsü durumu
        self._lp_state = 0.0
        self._rain_env_phase = 0.0

    def open_read(self):
        self.open(QIODevice.OpenModeFlag.ReadOnly)

    def writeData(self, data: bytes) -> int:
        return 0

    def bytesAvailable(self) -> int:
        return 8192 + super().bytesAvailable()

    def synthesize_samples(self, n_samples: int) -> np.ndarray:
        """Test edilebilir saf PCM üretici (float32, -1..1)."""
        if n_samples <= 0 or self.mode == "off":
            return np.zeros(max(0, n_samples), dtype=np.float32)

        white = self._rng.uniform(-1.0, 1.0, size=n_samples).astype(np.float32)

        if self.mode == "rain":
            # 3-kutup pembe gürültü + yavaş yağmur yoğunluğu modülasyonu
            out = np.empty(n_samples, dtype=np.float32)
            b0, b1, b2 = self._b0, self._b1, self._b2
            for i in range(n_samples):
                w = float(white[i])
                b0 = 0.99765 * b0 + w * 0.0990460
                b1 = 0.96300 * b1 + w * 0.2965164
                b2 = 0.57000 * b2 + w * 1.0526913
                out[i] = (b0 + b1 + b2 + w * 0.1848) * 0.09
            self._b0, self._b1, self._b2 = b0, b1, b2

            # Hafif yağmur dalgalanması (0.25 Hz)
            t_idx = np.arange(n_samples, dtype=np.float32) / float(self.sample_rate)
            mod = 0.85 + 0.15 * np.sin(2.0 * math.pi * 0.22 * t_idx + self._rain_env_phase)
            self._rain_env_phase = (self._rain_env_phase + 2.0 * math.pi * 0.22 * (n_samples / float(self.sample_rate))) % (2.0 * math.pi)
            out = out * mod

            # Ara sıra düşen yumuşak yağmur damlası pıtırtıları
            drop_mask = self._rng.random(n_samples) < 0.0012
            if np.any(drop_mask):
                out[drop_mask] += self._rng.uniform(-0.18, 0.18, size=int(np.sum(drop_mask))).astype(np.float32)
            return np.clip(out * self.gain, -0.95, 0.95)

        if self.mode == "vinyl":
            # Sıcak analog alt-zemin (low-pass) + organik mikro toz & plak çıtırtısı
            base = np.empty(n_samples, dtype=np.float32)
            lp = self._lp_state
            for i in range(n_samples):
                lp = lp * 0.94 + float(white[i]) * 0.06
                base[i] = lp * 0.22
            self._lp_state = lp

            # Mikro toz (yüksek sıklıkta çok hafif) + nadir sıcak plak çıtırtısı
            dust_mask = self._rng.random(n_samples) < 0.0045
            if np.any(dust_mask):
                base[dust_mask] += self._rng.uniform(-0.12, 0.12, size=int(np.sum(dust_mask))).astype(np.float32)

            pop_mask = self._rng.random(n_samples) < 0.00045
            pop_indices = np.where(pop_mask)[0]
            for pidx in pop_indices:
                amp = float(self._rng.choice([-1.0, 1.0]) * self._rng.uniform(0.28, 0.62))
                decay_len = min(14, n_samples - pidx)
                for k in range(decay_len):
                    base[pidx + k] += amp * math.exp(-k * 0.45)

            return np.clip(base * self.gain, -0.95, 0.95)

        return np.zeros(n_samples, dtype=np.float32)

    def readData(self, maxlen: int) -> bytes:
        n_samples = max(0, maxlen // 2)
        if n_samples == 0:
            return b""
        samples = self.synthesize_samples(n_samples)
        pcm16 = np.clip(np.round(samples * 32767.0), -32768, 32767).astype(np.int16)
        return pcm16.tobytes()


class AmbienceSynthesizer(QObject):
    """Müzik çalma durumuna duyarlı, sıfır dosya boyutlu gerçek zamanlı ambiyans motoru."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._mode: str = "off"          # "off" | "vinyl" | "rain"
        self._volume: int = 35           # 0..100
        self._music_playing: bool = False
        self._sink: Optional[QAudioSink] = None
        self._dev = _SynthPCMDevice(sample_rate=22050, parent=self)
        self._dev.open_read()

    def get_mode(self) -> str:
        return self._mode

    def get_volume(self) -> int:
        return self._volume

    def set_mode(self, mode: str):
        m = (mode or "off").strip().lower()
        if m not in ("off", "vinyl", "rain"):
            m = "off"
        self._mode = m
        self._dev.mode = m
        self._sync_sink_state()

    def set_volume(self, vol: int):
        self._volume = max(0, min(100, int(vol)))
        self._dev.gain = (self._volume / 100.0) * 0.75
        if self._sink is not None:
            self._sink.setVolume(self._volume / 100.0)

    def set_music_playing(self, playing: bool):
        self._music_playing = bool(playing)
        self._sync_sink_state()

    def set_output_device(self, audio_device):
        if self._sink is not None:
            try:
                self._sink.stop()
            except Exception:
                pass
            self._sink = None
        self._sync_sink_state(explicit_device=audio_device)

    def _ensure_sink(self, explicit_device=None):
        if self._sink is not None:
            return
        try:
            dev = explicit_device or QMediaDevices.defaultAudioOutput()
            if dev.isNull():
                return
            fmt = QAudioFormat()
            fmt.setSampleRate(22050)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            self._sink = QAudioSink(dev, fmt, self)
            self._sink.setVolume(self._volume / 100.0)
        except Exception:
            self._sink = None

    def _sync_sink_state(self, explicit_device=None):
        should_run = (self._mode != "off" and self._music_playing and self._volume > 0)
        if should_run:
            self._ensure_sink(explicit_device)
            if self._sink is not None:
                try:
                    from PySide6.QtMultimedia import QAudio
                    if self._sink.state() != QAudio.State.ActiveState:
                        self._sink.start(self._dev)
                except Exception:
                    pass
        else:
            if self._sink is not None:
                try:
                    self._sink.stop()
                except Exception:
                    pass
