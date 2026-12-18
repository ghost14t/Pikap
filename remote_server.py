"""
Pikap - Wi-Fi Yerel Ağ Telefon Kumandası & Pikap Jam (Ortak Dinleme)
Güvenli 8 karakterli secrets token doğrulamalı, sabit zamanlı hmac.compare_digest,
XSS'e kapalı (sıfır innerHTML, yalnızca createElement + textContent) ve ThreadingHTTPServer + QObject köprülü sunucu.
"""

import hmac
import json
import logging
import secrets
import socket
import string
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from typing import Optional, List, Dict, Any
from urllib.parse import urlparse, parse_qs

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QPixmap, QImage

logger = logging.getLogger("pikap.remote")


def get_local_ip() -> str:
    """Bilgisayarın yerel ağ IP adresini döndürür."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
    except Exception:
        ip = "127.0.0.1"
    finally:
        s.close()
    return ip


def _generate_token(length: int = 8) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _tr_fold(s: str) -> str:
    return (s or "").replace("İ", "i").replace("I", "ı").lower()


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>Pikap Remote &amp; Jam</title>
<style>
  :root { --accent: #FF4D5E; }
  * { box-sizing: border-box; margin: 0; padding: 0; -webkit-tap-highlight-color: transparent; }
  body {
    background-color: #0E0E10;
    color: #F5F5F7;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    display: flex;
    flex-direction: column;
    align-items: center;
    min-height: 100vh;
    padding: 20px;
    gap: 16px;
  }
  .card {
    background: #141416;
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 24px;
    padding: 24px 20px;
    width: 100%;
    max-width: 400px;
    display: flex;
    flex-direction: column;
    align-items: center;
    box-shadow: 0 16px 36px rgba(0,0,0,0.5);
  }
  .cover-wrap {
    width: 180px;
    height: 180px;
    border-radius: 16px;
    background: #1B1B1F;
    box-shadow: 0 10px 24px rgba(0,0,0,0.45);
    margin-bottom: 18px;
    overflow: hidden;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .cover-wrap img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: none;
  }
  .title {
    font-size: 18px;
    font-weight: 700;
    text-align: center;
    margin-bottom: 6px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    width: 100%;
  }
  .artist {
    font-size: 14px;
    color: #A1A1AA;
    text-align: center;
    margin-bottom: 16px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    width: 100%;
  }
  .progress-wrap { width: 100%; margin-bottom: 18px; }
  .progress-bar {
    width: 100%;
    height: 6px;
    background: rgba(255,255,255,0.12);
    border-radius: 3px;
    overflow: hidden;
    cursor: pointer;
  }
  .progress-fill {
    height: 100%;
    width: 0%;
    background: var(--accent);
    border-radius: 3px;
    transition: width 0.25s linear;
  }
  .time-row {
    display: flex;
    justify-content: space-between;
    font-size: 11px;
    color: #A1A1AA;
    margin-top: 6px;
  }
  .controls {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 24px;
    margin-bottom: 20px;
    width: 100%;
  }
  .btn {
    background: #1B1B1F;
    border: 1px solid rgba(255, 255, 255, 0.12);
    color: #FFF;
    border-radius: 50%;
    width: 48px;
    height: 48px;
    display: flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
  }
  .btn:active { transform: scale(0.95); }
  .btn.play {
    background: var(--accent);
    color: #0E0E10;
    width: 62px;
    height: 62px;
    border: none;
  }
  .slider-box {
    width: 100%;
    display: flex;
    align-items: center;
    gap: 12px;
    color: #A1A1AA;
  }
  input[type="range"] { flex: 1; accent-color: var(--accent); height: 6px; }
  .auth-err {
    margin-top: 12px;
    font-size: 12px;
    color: #FF6B78;
    display: none;
  }
  .jam-header {
    width: 100%;
    font-size: 15px;
    font-weight: 700;
    margin-bottom: 10px;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .jam-badge {
    font-size: 11px;
    color: var(--accent);
    background: rgba(255,255,255,0.06);
    padding: 3px 8px;
    border-radius: 999px;
  }
  .search-input {
    width: 100%;
    background: #1B1B1F;
    color: #F5F5F7;
    border: 1px solid rgba(255,255,255,0.12);
    border-radius: 12px;
    padding: 10px 12px;
    font-size: 14px;
    margin-bottom: 12px;
    outline: none;
  }
  .search-input:focus { border-color: var(--accent); }
  .song-list {
    width: 100%;
    display: flex;
    flex-direction: column;
    gap: 8px;
    max-height: 240px;
    overflow-y: auto;
  }
  .song-row {
    width: 100%;
    background: #1B1B1F;
    border: 1px solid rgba(255,255,255,0.06);
    border-radius: 12px;
    padding: 10px 12px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }
  .song-meta { min-width: 0; flex: 1; }
  .song-t {
    font-size: 13px;
    font-weight: 600;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .song-a {
    font-size: 12px;
    color: #A1A1AA;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .add-btn {
    background: var(--accent);
    color: #0E0E10;
    border: none;
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12px;
    font-weight: 700;
    cursor: pointer;
    flex-shrink: 0;
  }
  .empty-txt {
    font-size: 12px;
    color: #71717A;
    text-align: center;
    padding: 8px 0;
  }
</style>
</head>
<body>
<div class="card">
  <div class="cover-wrap">
    <img id="coverImg" alt="Cover">
    <svg id="coverFallback" width="56" height="56" viewBox="0 0 24 24" fill="none" stroke="#52525B" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      <path d="M9 18V5l12-2v13"></path>
      <circle cx="6" cy="18" r="3"></circle>
      <circle cx="18" cy="16" r="3"></circle>
    </svg>
  </div>
  <div class="title" id="title">Müzik Bekleniyor</div>
  <div class="artist" id="artist">Pikap</div>

  <div class="progress-wrap">
    <div class="progress-bar" id="progressBar">
      <div class="progress-fill" id="progressFill"></div>
    </div>
    <div class="time-row">
      <span id="posTxt">0:00</span>
      <span id="durTxt">0:00</span>
    </div>
  </div>

  <div class="controls">
    <button class="btn" onclick="sendCmd('prev')" aria-label="Önceki">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
        <path d="M6 6h2v12H6zm3.5 6 8.5 6V6z"/>
      </svg>
    </button>
    <button class="btn play" id="playBtn" onclick="sendCmd('play_pause')" aria-label="Oynat / Duraklat">
      <svg id="iconPlay" width="26" height="26" viewBox="0 0 24 24" fill="currentColor">
        <path d="M8 5v14l11-7z"/>
      </svg>
      <svg id="iconPause" width="26" height="26" viewBox="0 0 24 24" fill="currentColor" style="display:none;">
        <path d="M6 19h4V5H6v14zm8-14v14h4V5h-4z"/>
      </svg>
    </button>
    <button class="btn" onclick="sendCmd('next')" aria-label="Sonraki">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
        <path d="M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z"/>
      </svg>
    </button>
  </div>

  <div class="slider-box">
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon>
    </svg>
    <input type="range" id="vol" min="0" max="100" value="70" oninput="sendVol(this.value)">
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon>
      <path d="M15.54 8.46a5 5 0 0 1 0 7.07"></path>
      <path d="M19.07 4.93a10 10 0 0 1 0 14.14"></path>
    </svg>
  </div>
  <div class="auth-err" id="authErr">Yetkilendirme hatası: geçersiz veya eksik token.</div>
</div>

<div class="card">
  <div class="jam-header">
    <span>Pikap Jam</span>
    <span class="jam-badge">Ortak Kuyruk</span>
  </div>
  <input class="search-input" id="jamSearch" type="search" placeholder="Kütüphanede şarkı ara..." autocomplete="off">
  <div class="song-list" id="searchResults"></div>
  <div class="jam-header" style="margin-top:14px;">
    <span>Sıradaki Kuyruk</span>
    <span class="jam-badge" id="queueCount">0</span>
  </div>
  <div class="song-list" id="queueList"></div>
</div>

<script>
  const token = new URLSearchParams(window.location.search).get('t') || '';
  let lastDurationMs = 0;
  let lastCoverHash = '';
  let searchTimer = null;

  async function requestWakeLock() {
    try {
      if ('wakeLock' in navigator) {
        await navigator.wakeLock.request('screen');
      }
    } catch (_) {}
  }
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') requestWakeLock();
  });
  requestWakeLock();

  function fmtMs(ms) {
    const s = Math.max(0, Math.floor((ms || 0) / 1000));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return m + ':' + (r < 10 ? '0' : '') + r;
  }

  function apiFetch(path, opts = {}) {
    const sep = path.includes('?') ? '&' : '?';
    return fetch(path + sep + 't=' + encodeURIComponent(token), opts);
  }

  function sendCmd(cmd) {
    apiFetch('/api/' + cmd, { method: 'POST' }).then(() => setTimeout(updateStatus, 120));
  }
  function sendVol(val) {
    apiFetch('/api/volume?val=' + encodeURIComponent(val), { method: 'POST' });
  }

  function clearChildren(el) {
    while (el.firstChild) {
      el.removeChild(el.firstChild);
    }
  }

  function renderSongList(container, songs, withAddBtn) {
    clearChildren(container);
    if (!songs || songs.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'empty-txt';
      empty.textContent = withAddBtn ? 'Sonuç bulunamadı.' : 'Kuyruk şu an boş.';
      container.appendChild(empty);
      return;
    }
    for (const s of songs) {
      const row = document.createElement('div');
      row.className = 'song-row';

      const meta = document.createElement('div');
      meta.className = 'song-meta';

      const t = document.createElement('div');
      t.className = 'song-t';
      t.textContent = s.title || 'Bilinmeyen';

      const a = document.createElement('div');
      a.className = 'song-a';
      a.textContent = s.artist || '';

      meta.appendChild(t);
      meta.appendChild(a);
      row.appendChild(meta);

      if (withAddBtn) {
        const btn = document.createElement('button');
        btn.className = 'add-btn';
        btn.textContent = '+ Sıraya Ekle';
        btn.addEventListener('click', () => {
          btn.disabled = true;
          btn.textContent = 'Eklendi';
          apiFetch('/api/queue?songId=' + encodeURIComponent(String(s.id)), { method: 'POST' })
            .then(() => setTimeout(refreshQueue, 150));
        });
        row.appendChild(btn);
      }
      container.appendChild(row);
    }
  }

  function refreshLibrary(q) {
    apiFetch('/api/library?q=' + encodeURIComponent(q || ''))
      .then(r => r.ok ? r.json() : { songs: [] })
      .then(d => renderSongList(document.getElementById('searchResults'), d.songs || [], true))
      .catch(() => {});
  }

  function refreshQueue() {
    apiFetch('/api/queue')
      .then(r => r.ok ? r.json() : { queue: [] })
      .then(d => {
        const q = d.queue || [];
        document.getElementById('queueCount').textContent = String(q.length);
        renderSongList(document.getElementById('queueList'), q, false);
      })
      .catch(() => {});
  }

  document.getElementById('jamSearch').addEventListener('input', (e) => {
    clearTimeout(searchTimer);
    const val = e.target.value;
    searchTimer = setTimeout(() => refreshLibrary(val), 200);
  });

  document.getElementById('progressBar').addEventListener('click', (e) => {
    if (!lastDurationMs) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const targetMs = Math.floor(ratio * lastDurationMs);
    apiFetch('/api/seek?ms=' + targetMs, { method: 'POST' }).then(() => setTimeout(updateStatus, 120));
  });

  function updateStatus() {
    apiFetch('/api/status')
      .then(r => {
        if (r.status === 401 || r.status === 403) {
          document.getElementById('authErr').style.display = 'block';
          throw new Error('401');
        }
        document.getElementById('authErr').style.display = 'none';
        return r.json();
      })
      .then(d => {
        document.getElementById('title').textContent = d.title || 'Müzik seçilmedi';
        document.getElementById('artist').textContent = d.artist || 'Pikap';
        if (d.accent) document.documentElement.style.setProperty('--accent', d.accent);
        document.getElementById('iconPlay').style.display = d.is_playing ? 'none' : 'block';
        document.getElementById('iconPause').style.display = d.is_playing ? 'block' : 'none';
        if (d.volume !== undefined) document.getElementById('vol').value = d.volume;

        lastDurationMs = d.duration_ms || 0;
        const pos = d.position_ms || 0;
        document.getElementById('posTxt').textContent = fmtMs(pos);
        document.getElementById('durTxt').textContent = fmtMs(lastDurationMs);
        const pct = lastDurationMs > 0 ? Math.min(100, (pos / lastDurationMs) * 100) : 0;
        document.getElementById('progressFill').style.width = pct.toFixed(1) + '%';

        const img = document.getElementById('coverImg');
        const fb = document.getElementById('coverFallback');
        if (d.has_cover && d.cover_hash !== lastCoverHash) {
          lastCoverHash = d.cover_hash;
          img.src = '/api/cover?t=' + encodeURIComponent(token) + '&h=' + encodeURIComponent(d.cover_hash);
          img.style.display = 'block';
          fb.style.display = 'none';
        } else if (!d.has_cover) {
          lastCoverHash = '';
          img.style.display = 'none';
          fb.style.display = 'block';
        }
      })
      .catch(() => {});
  }
  setInterval(updateStatus, 1000);
  setInterval(refreshQueue, 3000);
  updateStatus();
  refreshLibrary('');
  refreshQueue();
</script>
</body>
</html>
"""


class RemoteBridge(QObject):
    """HTTP iş parçacığından ana Qt iş parçacığına güvenli komut köprüsü."""

    play_pause_requested = Signal()
    next_requested = Signal()
    prev_requested = Signal()
    volume_requested = Signal(int)
    seek_requested = Signal(int)
    enqueue_song_requested = Signal(int)


class _PikapThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        super().server_bind()


class RemoteRequestHandler(BaseHTTPRequestHandler):
    server_owner = None  # RemoteControlServer referansı

    def log_message(self, format, *args):
        pass  # Konsolu meşgul etme

    def _send_security_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")

    def _is_authorized(self, parsed) -> bool:
        owner = self.server_owner
        if not owner or not owner.token:
            return False
        qs = parse_qs(parsed.query, encoding="utf-8")
        q_token = (qs.get("t") or [""])[0]
        if q_token and hmac.compare_digest(q_token, owner.token):
            return True
        auth_hdr = self.headers.get("Authorization", "").strip()
        if auth_hdr.lower().startswith("bearer "):
            auth_hdr = auth_hdr[7:].strip()
        if auth_hdr and hmac.compare_digest(auth_hdr, owner.token):
            return True
        return False

    def _send_json(self, code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            parsed = urlparse(self.path)
            owner = self.server_owner
            if not owner:
                self.send_error(500)
                return

            if parsed.path in ("/", "/index.html"):
                body = HTML_TEMPLATE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self._send_security_headers()
                self.end_headers()
                self.wfile.write(body)
                return

            if parsed.path.startswith("/api/"):
                if not self._is_authorized(parsed):
                    self._send_json(401, {"error": "unauthorized"})
                    return

                if parsed.path == "/api/status":
                    self._send_json(200, owner.get_status_snapshot())
                    return

                if parsed.path == "/api/library":
                    qs = parse_qs(parsed.query, encoding="utf-8")
                    q = (qs.get("q") or [""])[0]
                    self._send_json(200, {"songs": owner.search_library_snapshot(q)})
                    return

                if parsed.path == "/api/queue":
                    self._send_json(200, {"queue": owner.get_queue_snapshot()})
                    return

                if parsed.path == "/api/cover":
                    cover_bytes, mime = owner.get_cover_bytes()
                    if not cover_bytes:
                        self.send_response(204)
                        self._send_security_headers()
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", mime)
                    self.send_header("Content-Length", str(len(cover_bytes)))
                    self._send_security_headers()
                    self.end_headers()
                    self.wfile.write(cover_bytes)
                    return

            self._send_json(404, {"error": "not_found"})
        except Exception as e:
            logger.debug("Remote GET hatası: %s", e)

    def do_POST(self):
        try:
            parsed = urlparse(self.path)
            owner = self.server_owner
            if not owner:
                self.send_error(500)
                return

            if not parsed.path.startswith("/api/"):
                self._send_json(404, {"error": "not_found"})
                return

            if not self._is_authorized(parsed):
                self._send_json(401, {"error": "unauthorized"})
                return

            bridge = owner.bridge
            if parsed.path == "/api/play_pause":
                bridge.play_pause_requested.emit()
            elif parsed.path == "/api/next":
                bridge.next_requested.emit()
            elif parsed.path == "/api/prev":
                bridge.prev_requested.emit()
            elif parsed.path == "/api/volume":
                qs = parse_qs(parsed.query, encoding="utf-8")
                if "val" not in qs:
                    self._send_json(400, {"error": "missing_val"})
                    return
                try:
                    vol = max(0, min(100, int(qs["val"][0])))
                except (ValueError, TypeError):
                    self._send_json(400, {"error": "invalid_volume"})
                    return
                bridge.volume_requested.emit(vol)
            elif parsed.path == "/api/seek":
                qs = parse_qs(parsed.query, encoding="utf-8")
                if "ms" not in qs:
                    self._send_json(400, {"error": "missing_ms"})
                    return
                try:
                    ms = max(0, int(qs["ms"][0]))
                except (ValueError, TypeError):
                    self._send_json(400, {"error": "invalid_ms"})
                    return
                bridge.seek_requested.emit(ms)
            elif parsed.path == "/api/queue":
                qs = parse_qs(parsed.query, encoding="utf-8")
                if "songId" not in qs:
                    self._send_json(400, {"error": "missing_songId"})
                    return
                try:
                    song_id = int(qs["songId"][0])
                    if song_id <= 0:
                        raise ValueError("non_positive")
                except (ValueError, TypeError):
                    self._send_json(400, {"error": "invalid_songId"})
                    return
                bridge.enqueue_song_requested.emit(song_id)
                self._send_json(200, {"status": "queued", "songId": song_id})
                return
            else:
                self._send_json(404, {"error": "not_found"})
                return

            self._send_json(200, {"status": "ok"})
        except Exception as e:
            logger.debug("Remote POST hatası: %s", e)


class RemoteControlServer:
    """Arka planda çalışan güvenli Wi-Fi Kumanda ve Pikap Jam Sunucusu."""

    def __init__(self, port: int = 8899):
        self.port = port
        self.ip = get_local_ip()
        self.token: str = ""
        self.bridge = RemoteBridge()
        self.server: Optional[_PikapThreadingHTTPServer] = None
        self.thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._cover_path: Optional[str] = None
        self._library_cache: List[Dict[str, Any]] = []
        self._queue_cache: List[Dict[str, Any]] = []
        self._status = {
            "title": "Müzik seçilmedi",
            "artist": "Pikap",
            "is_playing": False,
            "volume": 70,
            "position_ms": 0,
            "duration_ms": 0,
            "accent": "#FF4D5E",
            "has_cover": False,
            "cover_hash": "",
        }

    def is_running(self) -> bool:
        return self.server is not None

    def get_url(self) -> str:
        if not self.token:
            return f"http://{self.ip}:{self.port}/"
        return f"http://{self.ip}:{self.port}/?t={self.token}"

    def get_qr_pixmap(self, size: int = 160) -> Optional[QPixmap]:
        """qrcode paketi varsa bağlantı QR kodunu QPixmap olarak döndürür, yoksa None."""
        try:
            import io
            import qrcode
            img = qrcode.make(self.get_url())
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            qimg = QImage.fromData(buf.getvalue(), "PNG")
            if not qimg.isNull():
                return QPixmap.fromImage(qimg).scaled(size, size)
        except Exception:
            pass
        return None

    def update_library_cache(self, songs: List[Dict[str, Any]]):
        """Ana iş parçacığından kütüphane önbelleğini günceller (Pikap Jam araması için)."""
        compact = [
            {
                "id": int(s["id"]),
                "title": s.get("title") or "",
                "artist": s.get("artist") or "",
                "album": s.get("album") or "",
                "duration": int(s.get("duration") or 0),
            }
            for s in (songs or [])
            if s.get("id") is not None
        ]
        with self._lock:
            self._library_cache = compact

    def update_queue_cache(self, queue_songs: List[Dict[str, Any]]):
        """Ana iş parçacığından canlı sıradaki kuyruk önbelleğini günceller."""
        compact = [
            {
                "id": int(s.get("id") or 0),
                "title": s.get("title") or "",
                "artist": s.get("artist") or "",
            }
            for s in (queue_songs or [])[:50]
        ]
        with self._lock:
            self._queue_cache = compact

    def search_library_snapshot(self, query: str = "", limit: int = 40) -> List[Dict[str, Any]]:
        q = _tr_fold((query or "").strip())
        with self._lock:
            items = list(self._library_cache)
        if not q:
            return items[:limit]
        out = [
            s for s in items
            if q in _tr_fold(s.get("title", ""))
            or q in _tr_fold(s.get("artist", ""))
            or q in _tr_fold(s.get("album", ""))
        ]
        return out[:limit]

    def get_queue_snapshot(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._queue_cache)

    def update_state(self, *, title: Optional[str] = None, artist: Optional[str] = None,
                     is_playing: Optional[bool] = None, volume: Optional[int] = None,
                     position_ms: Optional[int] = None, duration_ms: Optional[int] = None,
                     accent: Optional[str] = None, cover_path: Optional[str] = ...):
        """Ana Qt iş parçacığından durum önbelleğini günceller."""
        with self._lock:
            if title is not None:
                self._status["title"] = title or "Müzik seçilmedi"
            if artist is not None:
                self._status["artist"] = artist or "Pikap"
            if is_playing is not None:
                self._status["is_playing"] = bool(is_playing)
            if volume is not None:
                self._status["volume"] = max(0, min(100, int(volume)))
            if position_ms is not None:
                self._status["position_ms"] = max(0, int(position_ms))
            if duration_ms is not None:
                self._status["duration_ms"] = max(0, int(duration_ms))
            if accent is not None:
                self._status["accent"] = accent
            if cover_path is not ...:
                self._cover_path = cover_path
                has = bool(cover_path and Path(cover_path).exists())
                self._status["has_cover"] = has
                self._status["cover_hash"] = str(hash(cover_path)) if has else ""

    def get_status_snapshot(self) -> dict:
        with self._lock:
            return dict(self._status)

    def get_cover_bytes(self):
        with self._lock:
            cp = self._cover_path
        if not cp:
            return None, "image/jpeg"
        p = Path(cp)
        if not p.exists():
            return None, "image/jpeg"
        try:
            mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
            return p.read_bytes(), mime
        except OSError:
            return None, "image/jpeg"

    def start(self) -> bool:
        if self.server is not None:
            return True
        try:
            self.ip = get_local_ip()
            self.token = _generate_token(8)
            RemoteRequestHandler.server_owner = self
            self.server = _PikapThreadingHTTPServer(("0.0.0.0", self.port), RemoteRequestHandler)
            self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
            self.thread.start()
            logger.info("Pikap Wi-Fi Kumandası & Pikap Jam çalışıyor: %s", self.get_url())
            return True
        except Exception as e:
            logger.error("Wi-Fi Kumandası başlatılamadı: %s", e)
            self.server = None
            return False

    def stop(self):
        if self.server:
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception as e:
                logger.debug("Wi-Fi Kumanda kapatma hatası: %s", e)
            finally:
                self.server = None
                self.thread = None
                self.token = ""
