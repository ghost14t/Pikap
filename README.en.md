<div align="center">
  <img src="pikap_logo.png" alt="Pikap Logo" width="120" />
  <h1>Pikap — Offline-First Hi-Fi Desktop Music Player & Studio DSP</h1>
  <p>
    <a href="README.md">Türkçe</a> · <strong>English</strong>
  </p>
  <p>
    <strong>A modern Windows desktop music player with a 100% offline core, dual-deck true Crossfade & Gapless engine, Studio DSP, 4-Engine Song Recognition, and Pikap Jam Wi-Fi Remote.</strong>
  </p>
  <p>
    <img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D6?style=for-the-badge&logo=windows" alt="Windows" />
    <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
    <img src="https://img.shields.io/badge/UI-PySide6%20%2F%20Qt6-41CD52?style=for-the-badge&logo=qt&logoColor=white" alt="PySide6" />
    <img src="https://img.shields.io/badge/Tests-26%2F26%20Passing-10B981?style=for-the-badge" alt="Tests" />
    <img src="https://img.shields.io/badge/License-GPLv3-FF4D5E?style=for-the-badge" alt="License GPLv3" />
  </p>
</div>

---

## Screenshots

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/dark_home.png" alt="Home View (Dark Theme)" />
      <br /><sub><b>Home</b> — Customizable sections, quick access grid, and floating glass player bar</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/dark_library.png" alt="Library & A-Z Fast Scroller" />
      <br /><sub><b>Library</b> — Filter chips, A–Z fast scroller, multi-select bulk actions, and waveform seekbar</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/dark_discover.png" alt="Discover & Download" />
      <br /><sub><b>Discover & Download</b> — Spotify/YouTube resolver, 4-engine song recognition, and deduplication</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/light_settings.png" alt="Light Theme & Settings" />
      <br /><sub><b>Light Theme & Settings</b> — Dynamic accent colors, animated backgrounds, and TR/EN i18n</sub>
    </td>
  </tr>
</table>

---

## Key Features

### Hi-Fi Audio Engine & Studio DSP (`player.py` & `ambience_synth.py`)
- **Dual-Deck True Crossfade & Gapless Playback:** 10s pre-buffered gapless transitions, real overlapping `0–12s` crossfade, `30 ms` anti-pop start, and `120 ms` soft pause/resume fade.
- **3-Band Studio Punch DSP & True-Peak Limiter:** 10-band PreEQ, 3-band multiband compressor (`20–220 Hz`, `220–3600 Hz`, `3.6–20 kHz`), `-2.0 dB` digital headroom, `alimiter` brickwall clipping protection, Karaoke Vocal Remover (`-10.5 dB`), Skip Silence, and Spatial Virtualizer.
- **DJ Mix & Tone Studio:** Live Bass / Vocal / Treble sliders, quick audio presets, Tempo control (`0.75x – 1.35x`), and BPM Smart Automix.
- **Zero-File Real-Time PCM Ambience Synthesizer:** Synthesizes **Analog Vinyl Crackle** and **Soft Rain** (3-pole pink noise) on the fly with zero external audio assets.
- **Per-Track Intro/Outro Trim, A–B Loop, Private Session, Per-Device Audio Profiles, Cold-Start Resume (up to 200 queue tracks)** and **Live Sleep Timer Pill (`+10m` / `×`)**.

### Smart Download Engine & 4-Engine Song Recognition (`downloader.py` & `song_recognizer.py`)
- **Smart Deduplication (`DownloadDeduplicator`):** Normalizes Spotify, YouTube, VEVO, `- Topic`, and Turkish character variations into a single canonical signature so duplicate tracks are never downloaded twice.
- **Resilient Download Queue:** `Semaphore(2)` concurrency, instant cancel & `.part` cleanup, Range-chunk resume, 3× exponential retry, and automatic synced `.lrc` lyrics download.
- **4-Engine "What's This Song?":** Live microphone waveform or typed lyric snippets searched in parallel across **Genius + YouTube Lyrics + LRCLIB + iTunes**, with instant iTunes 30s AAC preview fallback.
- **Playlist Follow & Sync:** Follow Spotify (`intl-*` / `spotify:playlist:` URIs) and YouTube playlists and download only newly added tracks on sync.

### Modern UI, Library & Synced Lyrics (`ui/`)
- **Dark Graphite & Clean Light Themes:** Full dark/light/system (`Auto`) theming, dynamic cover-art accent extraction, 0 ms startup theme preload, and HiDPI / refresh-rate display optimization.
- **Customizable Home Screen:** Toggle and rename all 8 Home sections, plus up to 4 Pinned Playlists with automatic 2×2 collage artwork.
- **Power Library Tools:** Modern `EditDetailsDialog` (square cropper, undo, mutagen UTF-8/CP1254 tagging), One-Click Metadata & Cover Auto-Enricher, Natural Language Command Search (`"play my favorites"`, `"90s"`, `"chill rock"`), JSON & `.m3u8` backup/restore.
- **Enhanced LRC & Lyric Share Card:** Word-level `<mm:ss.xx>` karaoke, UTF-8 BOM + CP1254 encoding repair, `±ms` lyric sync offset, and high-resolution lyric story share cards.

### Pikap Jam & Hardened Wi-Fi Remote (`remote_server.py`)
- **Pikap Jam (Shared Queue):** Friends on the same Wi-Fi can search your library (`/api/library?q=...`) and queue tracks live (`POST /api/queue?songId=...`) from any phone browser.
- **Security Hardening:** Off by default, cryptographic 8-character `secrets` token, constant-time `hmac.compare_digest` (`401 Unauthorized`), zero `innerHTML` (strict `createElement` + `textContent` DOM XSS protection), and HTTP security headers (`nosniff`, `DENY`, `no-referrer`, `no-store`).

> **Offline Note:** All core playback, library management, DSP, tagging, backup, and ambience features work **100% offline**. Discover, lyrics/cover enrichment, and online radio optionally use the internet.

---

## Download & Installation

### 1. One-Click Downloader (Windows — Recommended)
Download and run **`Pikap_Downloader.exe`** from the [Latest Release](https://github.com/ghost14t/Pikap/releases/latest):
- Automatically downloads the latest `Pikap.exe`,
- Installs to `%LOCALAPPDATA%\Pikap\`,
- Creates a Desktop shortcut and launches Pikap.

Or download the portable **`Pikap.exe`** directly from [Releases](https://github.com/ghost14t/Pikap/releases/latest) and run without installation.

### 2. Run from Source
```powershell
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

### 3. Run Automated Tests & Build EXE
```powershell
# Run full automated test suite (26/26)
python -m unittest discover -s tests -p "test_*.py" -v

# Build standalone Pikap.exe
pyinstaller --noconfirm Pikap.spec
```

---

## License & Legal Disclaimer
- **License:** Licensed under the [GNU General Public License v3.0 (GPL-3.0)](LICENSE). Third-party open-source dependencies (`PySide6` — LGPLv3, `mutagen` — GPLv2, `FFmpeg` — LGPL/GPL, `yt-dlp` — Unlicense) remain subject to their respective licenses.
- **Copyright & Usage Responsibility:** Pikap is a non-commercial, personal and educational local music player project. Optional online lookup/download tools are intended solely for royalty-free, Creative Commons, or user-authorized content. Users are solely responsible for complying with applicable copyright laws and third-party Terms of Service.
- **Trademarks:** This project is not affiliated with, endorsed by, or associated with Spotify AB, Apple Inc., Google LLC / YouTube, or Genius. All trademarks belong to their respective owners.
