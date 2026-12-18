"""
Pikap - Çevrim Dışı Arka Plan Ses Analizörü & Dalga Formu Üreticisi
imageio-ffmpeg + numpy ile QThreadPool üzerinde düşük öncelikte çalışır.
"""

import os
import sys
import math
import logging
import subprocess
from typing import Dict, Any, List, Optional, Set
from collections import deque

import numpy as np
from PySide6.QtCore import QObject, Signal, QRunnable, QThreadPool, QTimer

logger = logging.getLogger("pikap")

_FFMPEG_EXE: Optional[str] = None


def get_ffmpeg_exe() -> str:
    global _FFMPEG_EXE
    if _FFMPEG_EXE is None:
        import imageio_ffmpeg
        _FFMPEG_EXE = imageio_ffmpeg.get_ffmpeg_exe()
    return _FFMPEG_EXE


def _run_ffmpeg_pcm(file_path: str, sample_rate: int = 8000,
                    start_sec: Optional[float] = None,
                    duration_sec: Optional[float] = None) -> np.ndarray:
    """ffmpeg ile ses dosyasını mono float32 (-1..1) PCM dizisine çevirir."""
    exe = get_ffmpeg_exe()
    cmd = [exe, "-nostdin", "-hide_banner", "-loglevel", "error"]
    if start_sec is not None and start_sec > 0:
        cmd.extend(["-ss", f"{start_sec:.2f}"])
    cmd.extend(["-i", file_path])
    if duration_sec is not None and duration_sec > 0:
        cmd.extend(["-t", f"{duration_sec:.2f}"])
    cmd.extend(["-vn", "-ac", "1", "-ar", str(sample_rate), "-f", "s16le", "pipe:1"])

    kwargs: Dict[str, Any] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "timeout": 25,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

    proc = subprocess.run(cmd, **kwargs)
    if proc.returncode != 0 or not proc.stdout:
        err = proc.stderr.decode("utf-8", errors="ignore").strip() if proc.stderr else "ffmpeg failed"
        raise RuntimeError(err or "ffmpeg decode error")

    samples = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    return samples


def extract_waveform_buckets(file_path: str, num_buckets: int = 240) -> bytes:
    """Şarkıyı düşük örnekleme hızında (8 kHz) mono PCM'e çevirip uint8 BLOB üretir."""
    samples = _run_ffmpeg_pcm(file_path, sample_rate=8000)
    if samples.size == 0:
        raise RuntimeError("Empty audio stream")

    n = samples.size
    if n < num_buckets:
        abs_s = np.abs(samples)
        idx = np.linspace(0, n - 1, num_buckets).astype(int)
        vals = abs_s[idx]
    else:
        step = n // num_buckets
        trimmed = samples[:step * num_buckets].reshape(num_buckets, step)
        rms = np.sqrt(np.mean(trimmed * trimmed, axis=1))
        peak = np.max(np.abs(trimmed), axis=1)
        vals = 0.65 * rms + 0.35 * peak

    mx = float(np.max(vals)) if vals.size else 1.0
    if mx > 1e-6:
        vals = vals / mx
    u8 = np.clip(np.round(vals * 255.0), 8, 255).astype(np.uint8)
    return u8.tobytes()


_NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88], dtype=np.float32)
_MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17], dtype=np.float32)


def _estimate_key(chroma: np.ndarray) -> str:
    if np.sum(chroma) <= 1e-8:
        return "C maj"
    c_norm = (chroma - np.mean(chroma)) / (np.std(chroma) + 1e-8)
    best_score = -1e9
    best_key = "C maj"
    maj_n = (_MAJOR_PROFILE - np.mean(_MAJOR_PROFILE)) / np.std(_MAJOR_PROFILE)
    min_n = (_MINOR_PROFILE - np.mean(_MINOR_PROFILE)) / np.std(_MINOR_PROFILE)
    for shift in range(12):
        rolled = np.roll(c_norm, -shift)
        s_maj = float(np.dot(rolled, maj_n))
        if s_maj > best_score:
            best_score = s_maj
            best_key = f"{_NOTE_NAMES[shift]} maj"
        s_min = float(np.dot(rolled, min_n))
        if s_min > best_score:
            best_score = s_min
            best_key = f"{_NOTE_NAMES[shift]} min"
    return best_key


def analyze_audio_features(file_path: str, duration_ms: int = 0, bitrate: int = 0) -> Dict[str, Any]:
    """
    Şarkının ortasından 60 saniyelik kesiti 44100 Hz mono PCM olarak analiz eder:
    BPM, tonalite, enerji (0-1), ritmik oynaklık (0-1), parlaklık (0-1), ortalama ses (dBFS),
    ve 16 kHz üstü boşluk (sahte/upscaled yüksek bitrate tespiti).
    """
    dur_sec = max(0.0, (duration_ms or 0) / 1000.0)
    start_sec = max(0.0, (dur_sec - 60.0) / 2.0) if dur_sec > 70.0 else 0.0
    sr = 44100
    samples = _run_ffmpeg_pcm(file_path, sample_rate=sr, start_sec=start_sec, duration_sec=60.0)
    if samples.size < sr:
        # Çok kısa parça ise baştan dene
        samples = _run_ffmpeg_pcm(file_path, sample_rate=sr, start_sec=0.0, duration_sec=60.0)
    if samples.size < 2048:
        raise RuntimeError("Audio too short to analyze")

    # 1. Ortalama ses seviyesi ve enerji (0-1)
    rms = float(np.sqrt(np.mean(samples * samples)))
    loudness_db = 20.0 * math.log10(max(rms, 1e-6))
    energy = float(min(1.0, max(0.0, rms / 0.24)))

    # 2. Çerçeve bazlı STFT (2048 örnek, 512 hop -> ~86 Hz frame rate)
    frame_len = 2048
    hop = 512
    n_frames = (samples.size - frame_len) // hop
    if n_frames < 8:
        return {
            "bpm": 120.0,
            "musical_key": "C maj",
            "energy": round(energy, 4),
            "rhythm_var": 0.3,
            "brightness": 0.5,
            "loudness": round(loudness_db, 2),
            "is_upscaled": False,
        }

    # Bellek dostu örnekleme: en fazla ~3000 çerçeve
    stride = max(1, n_frames // 2500)
    indices = np.arange(0, n_frames * hop, hop * stride)[:2500]
    win = np.hanning(frame_len).astype(np.float32)

    frames = np.lib.stride_tricks.as_strided(
        samples,
        shape=(len(indices), frame_len),
        strides=(samples.strides[0] * hop * stride, samples.strides[0]),
    )
    mag = np.abs(np.fft.rfft(frames * win, axis=1))
    freqs = np.fft.rfftfreq(frame_len, d=1.0 / sr)

    # 3. Parlaklık (Spectral Centroid -> 0..1)
    mag_sum = np.sum(mag, axis=1) + 1e-8
    centroids = np.sum(mag * freqs[None, :], axis=1) / mag_sum
    avg_centroid = float(np.mean(centroids))
    brightness = float(min(1.0, max(0.0, (avg_centroid - 400.0) / 4200.0)))

    # 4. 16 kHz üstü spektrum kontrolü (sahte/upscaled dosya tespiti)
    is_upscaled = False
    if bitrate and bitrate >= 192:
        mid_mask = (freqs >= 2000.0) & (freqs <= 12000.0)
        high_mask = freqs >= 16500.0
        mid_e = float(np.mean(mag[:, mid_mask])) if np.any(mid_mask) else 0.0
        high_e = float(np.mean(mag[:, high_mask])) if np.any(high_mask) else 0.0
        if mid_e > 0.05 and (high_e / (mid_e + 1e-9)) < 0.004:
            is_upscaled = True

    # 5. Tonalite (12-bin chromagram)
    chroma = np.zeros(12, dtype=np.float32)
    valid_bins = np.where((freqs >= 65.0) & (freqs <= 2100.0))[0]
    avg_spec = np.mean(mag[:, valid_bins], axis=0)
    for b_idx, f in zip(valid_bins, freqs[valid_bins]):
        midi = int(round(69 + 12 * math.log2(f / 440.0)))
        chroma[midi % 12] += float(avg_spec[b_idx - valid_bins[0]])
    musical_key = _estimate_key(chroma)

    # 6. BPM & Ritmik Oynaklık (onset flux otokorelasyonu)
    # Düşük frekans + vuruş bandı (40..3000 Hz)
    beat_mask = (freqs >= 40.0) & (freqs <= 3000.0)
    band_energy = np.sum(mag[:, beat_mask], axis=1)
    flux = np.maximum(0.0, np.diff(band_energy, prepend=band_energy[0]))

    flux_mean = float(np.mean(flux)) + 1e-8
    flux_std = float(np.std(flux))
    rhythm_var = float(min(1.0, max(0.0, (flux_std / flux_mean) / 2.2)))

    fps = sr / (hop * stride)
    f_centered = flux - np.mean(flux)
    if np.std(f_centered) > 1e-6 and len(f_centered) > 32:
        ac = np.correlate(f_centered, f_centered, mode="full")[len(f_centered) - 1:]
        min_lag = max(2, int(round(fps * 60.0 / 185.0)))
        max_lag = min(len(ac) - 1, int(round(fps * 60.0 / 60.0)))
        if max_lag > min_lag:
            best_lag = min_lag + int(np.argmax(ac[min_lag:max_lag + 1]))
            bpm = float(60.0 * fps / best_lag)
            # Çift/yarım tempo normalize (70-165 arası tercih)
            while bpm < 70.0:
                bpm *= 2.0
            while bpm > 175.0:
                bpm /= 2.0
        else:
            bpm = 120.0
    else:
        bpm = 120.0

    return {
        "bpm": round(bpm, 1),
        "musical_key": musical_key,
        "energy": round(energy, 4),
        "rhythm_var": round(rhythm_var, 4),
        "brightness": round(brightness, 4),
        "loudness": round(loudness_db, 2),
        "is_upscaled": is_upscaled,
    }


class _TaskSignals(QObject):
    waveform_done = Signal(int, bytes)
    features_done = Signal(int, dict)
    failed = Signal(int, str, str)  # (song_id, title, error_msg)


class _WaveformRunnable(QRunnable):
    def __init__(self, song: Dict[str, Any], db, signals: _TaskSignals):
        super().__init__()
        self.song = song
        self.db = db
        self.signals = signals
        self.setAutoDelete(True)

    def run(self):
        song_id = self.song["id"]
        fp = self.song.get("file_path") or ""
        try:
            if not fp or not os.path.exists(fp):
                return
            st = os.stat(fp)
            blob = extract_waveform_buckets(fp, 240)
            self.db.save_waveform(song_id, fp, st.st_size, st.st_mtime, blob)
            self.signals.waveform_done.emit(song_id, blob)
        except Exception as e:
            logger.warning("Waveform extraction failed for %s (%s): %s", self.song.get("title"), fp, e)
            self.signals.failed.emit(song_id, self.song.get("title") or os.path.basename(fp), str(e))


class _FeatureRunnable(QRunnable):
    def __init__(self, song: Dict[str, Any], db, signals: _TaskSignals, also_waveform: bool = True):
        super().__init__()
        self.song = song
        self.db = db
        self.signals = signals
        self.also_waveform = also_waveform
        self.setAutoDelete(True)

    def run(self):
        song_id = self.song["id"]
        fp = self.song.get("file_path") or ""
        try:
            if not fp or not os.path.exists(fp):
                self.signals.failed.emit(song_id, self.song.get("title") or "", "File not found")
                return
            st = os.stat(fp)
            metrics = analyze_audio_features(
                fp,
                duration_ms=int(self.song.get("duration") or 0),
                bitrate=int(self.song.get("bitrate") or 0),
            )
            self.db.save_song_analysis(song_id, fp, st.st_size, st.st_mtime, metrics)
            if self.also_waveform and self.db.get_waveform(song_id) is None:
                try:
                    blob = extract_waveform_buckets(fp, 240)
                    self.db.save_waveform(song_id, fp, st.st_size, st.st_mtime, blob)
                    self.signals.waveform_done.emit(song_id, blob)
                except Exception:
                    pass
            self.signals.features_done.emit(song_id, metrics)
        except Exception as e:
            logger.warning("Audio analysis skipped corrupt/unreadable file %s (%s): %s", self.song.get("title"), fp, e)
            self.signals.failed.emit(song_id, self.song.get("title") or os.path.basename(fp), str(e))


class AnalysisManager(QObject):
    """QThreadPool tabanlı, duraklatılabilir, öncelikli arka plan ses analiz yöneticisi."""

    waveform_ready = Signal(int, bytes)
    analysis_progress = Signal(int, int)   # (analyzed, total)
    analysis_finished = Signal(int)        # analyzed count
    analysis_error = Signal(str)           # kullanıcıya küçük bildirim için

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)

        self._signals = _TaskSignals()
        self._signals.waveform_done.connect(self.waveform_ready.emit)
        self._signals.features_done.connect(self._on_feature_done)
        self._signals.failed.connect(self._on_task_failed)

        self._queue: deque[Dict[str, Any]] = deque()
        self._queued_ids: Set[int] = set()
        self._in_flight_ids: Set[int] = set()
        self._waveform_in_flight: Set[int] = set()

        self._enabled: bool = self.db.get_setting("analysis_enabled", "1") == "1"
        self._paused: bool = False
        self._idle_only: bool = self.db.get_setting("analysis_idle_only", "0") == "1"
        self._is_playing: bool = False
        self._last_error_toast_count: int = 0

        self._pump_timer = QTimer(self)
        self._pump_timer.setInterval(350)
        self._pump_timer.timeout.connect(self._pump_next)

    def set_enabled(self, enabled: bool):
        self._enabled = bool(enabled)
        if not self._enabled:
            self._pump_timer.stop()
        elif not self._paused and self._queue:
            self._pump_timer.start()

    def set_idle_only(self, idle_only: bool):
        self._idle_only = bool(idle_only)

    def set_cpu_priority(self, mode: str):
        # "low" -> 2 threads max (or 1), "lowest" -> 1 thread
        self.pool.setMaxThreadCount(2 if mode == "normal" else 1)

    def set_playing_state(self, is_playing: bool):
        self._is_playing = bool(is_playing)

    def pause(self):
        self._paused = True
        self._pump_timer.stop()

    def resume(self):
        self._paused = False
        if self._enabled and self._queue:
            self._pump_timer.start()

    def is_paused(self) -> bool:
        return self._paused

    def prioritize_waveform(self, song: Optional[Dict[str, Any]]):
        """Çalan şarkının dalga formunu en yüksek öncelikte üretir."""
        if not song or not song.get("id"):
            return
        sid = song["id"]
        if sid in self._waveform_in_flight:
            return
        cached = self.db.get_waveform(sid)
        if cached:
            self.waveform_ready.emit(sid, cached)
            return
        self._waveform_in_flight.add(sid)
        runnable = _WaveformRunnable(song, self.db, self._signals)
        self.pool.start(runnable, priority=10)

    def enqueue_songs(self, songs: List[Dict[str, Any]]):
        if not self._enabled:
            return
        added = 0
        for s in songs:
            sid = s.get("id")
            if sid and sid not in self._queued_ids and sid not in self._in_flight_ids:
                self._queue.append(s)
                self._queued_ids.add(sid)
                added += 1
        if added > 0 and not self._paused:
            self._pump_timer.start()

    def start_pending_library_analysis(self):
        if not self._enabled:
            return
        pending = self.db.get_unanalyzed_songs()
        if pending:
            self.enqueue_songs(pending)

    def _pump_next(self):
        if not self._enabled or self._paused:
            return
        if self._idle_only and self._is_playing:
            return
        if len(self._in_flight_ids) >= self.pool.maxThreadCount():
            return
        if not self._queue:
            self._pump_timer.stop()
            analyzed, total = self.db.get_analysis_counts()
            self.analysis_finished.emit(analyzed)
            return

        song = self._queue.popleft()
        sid = song["id"]
        self._queued_ids.discard(sid)
        self._in_flight_ids.add(sid)
        runnable = _FeatureRunnable(song, self.db, self._signals, also_waveform=True)
        self.pool.start(runnable, priority=-1)

    def _on_feature_done(self, song_id: int, metrics: dict):
        self._in_flight_ids.discard(song_id)
        self._waveform_in_flight.discard(song_id)
        analyzed, total = self.db.get_analysis_counts()
        self.analysis_progress.emit(analyzed, total)

    def _on_task_failed(self, song_id: int, title: str, err: str):
        self._in_flight_ids.discard(song_id)
        self._waveform_in_flight.discard(song_id)
        if self._last_error_toast_count < 3:
            self._last_error_toast_count += 1
            self.analysis_error.emit(f"Atlandı (bozuk/okunamayan dosya): {title}")
