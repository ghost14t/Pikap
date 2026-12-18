import os
import sys
import time
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, r"C:\Users\ademu\.gemini\antigravity\scratch\pikap")

from PySide6.QtWidgets import QApplication

_APP = QApplication.instance() or QApplication([])

from db import Database
from downloader import (
    DownloadDeduplicator,
    DownloadQueueManager,
    parse_spotify_link,
    extract_spotify_track_id,
    secure_http_get,
    _cleanup_job_temp_files,
)
from song_recognizer import is_genius_editorial_noise, recognize_song_4_engines
from ui.discover_view import DiscoverViewWidget


class TestStage1DownloaderAndRecognition(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app_dir = Path(self.tmp.name)
        self.db = Database(app_dir=self.app_dir)
        DownloadDeduplicator.invalidate_cache()

    def tearDown(self):
        DownloadDeduplicator.invalidate_cache()
        self.tmp.cleanup()

    def test_deduplicator_canonical_signatures(self):
        s_sp = DownloadDeduplicator.compute_signature("Şımarık", "Tarkan")
        s_yt = DownloadDeduplicator.compute_signature("Tarkan - Şımarık (Official Video) [HD]", "Netd Müzik")
        s_vevo = DownloadDeduplicator.compute_signature("Simarik (Official Audio)", "TarkanVEVO")
        s_topic = DownloadDeduplicator.compute_signature("Şımarık", "Tarkan - Topic")
        s_reup = DownloadDeduplicator.compute_signature("Tarkan - Şımarık (Lyrics) 4K", "MüzikTürk")
        self.assertEqual(s_sp, s_yt)
        self.assertEqual(s_sp, s_vevo)
        self.assertEqual(s_sp, s_topic)
        self.assertEqual(s_sp, s_reup)

    def test_deduplicator_library_check_and_readd_after_delete(self):
        fp = self.db.library_dir / "tarkan.mp3"
        fp.write_bytes(b"ID3" + b"\x00" * 32)
        sid = self.db.add_song("Şımarık", "Tarkan", "Ölürüm Sana", 190000, str(fp), fp.name, 35)
        self.assertIsNotNone(sid)
        self.assertTrue(self.db.is_song_in_library("Tarkan - Şımarık (Official Video)", "Netd Müzik"))
        self.db.delete_song(sid, remove_file=True)
        DownloadDeduplicator.invalidate_cache()
        self.assertFalse(self.db.is_song_in_library("Şımarık", "Tarkan"))

    def test_deduplicator_performance_2000(self):
        t0 = time.perf_counter()
        for i in range(2000):
            DownloadDeduplicator.compute_signature(f"Şarkı Adı {i} (Official Video)", f"Sanatçı {i % 50} - Topic")
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 0.8)

    def test_spotify_uri_and_regional_urls(self):
        self.assertEqual(parse_spotify_link("spotify:track:4cOdK2wGLETKBW3PvgPWqT"), ("track", "4cOdK2wGLETKBW3PvgPWqT"))
        self.assertEqual(parse_spotify_link("spotify:album:1ATL5GLyefJaxhQzSPVrLX"), ("album", "1ATL5GLyefJaxhQzSPVrLX"))
        self.assertEqual(parse_spotify_link("spotify:playlist:37i9dQZF1DXcBWIGoYBM5M"), ("playlist", "37i9dQZF1DXcBWIGoYBM5M"))
        self.assertEqual(
            parse_spotify_link("https://open.spotify.com/intl-tr/track/4cOdK2wGLETKBW3PvgPWqT?si=abc"),
            ("track", "4cOdK2wGLETKBW3PvgPWqT"),
        )
        self.assertEqual(
            parse_spotify_link("https://open.spotify.com/intl-pt-BR/playlist/37i9dQZF1DXcBWIGoYBM5M"),
            ("playlist", "37i9dQZF1DXcBWIGoYBM5M"),
        )
        self.assertEqual(extract_spotify_track_id({"uri": "spotify:track:7ouMYWpwJ422jRcDASZB7P"}), "7ouMYWpwJ422jRcDASZB7P")

    def test_security_no_unverified_ssl_and_uri_scheme_rejection(self):
        dl_src = (Path(r"C:\Users\ademu\.gemini\antigravity\scratch\pikap") / "downloader.py").read_text(encoding="utf-8")
        self.assertNotIn("_create_unverified_context", dl_src)
        for bad in ("javascript:alert(1)", "file:///C:/Windows/win.ini", "data:text/html,<h1>x</h1>"):
            with self.assertRaises(ValueError):
                secure_http_get(bad)

    def test_download_queue_cancel_cleanup_and_token_guard(self):
        mgr = DownloadQueueManager(self.db, max_concurrent=2)
        with patch("downloader.DownloadWorker.start", lambda self_: None):
            code, jid = mgr.enqueue({"id": "v1", "title": "Deneme Şarkı", "artist": "Cem Karaca", "url": "https://example.com/v1"})
            self.assertEqual(code, "enqueued")
            self.assertIsNotNone(jid)
            # Duplicate active enqueue rejected
            code2, jid2 = mgr.enqueue({"id": "v2", "title": "Deneme Şarkı (Official Video)", "artist": "Cem Karaca", "url": "https://example.com/v2"})
            self.assertEqual(code2, "already_active")
            self.assertEqual(jid2, jid)

            # Create fake temp file and cancel
            part = self.db.library_dir / f".pikap_tmp_{jid}_audio.webm.part"
            part.write_bytes(b"partial")
            old_tok = mgr._jobs[jid]["token"]
            mgr.cancel_job(jid)
            self.assertFalse(part.exists())
            self.assertEqual(mgr._jobs[jid]["status"], "cancelled")

            # Late stale signal with old token must NOT revert status back to downloading
            mgr._on_worker_progress(jid, old_tok, 80.0)
            self.assertEqual(mgr._jobs[jid]["status"], "cancelled")

            # Batch enqueue skips active/library
            stats = mgr.enqueue_batch([
                {"id": "v3", "title": "Yeni Şarkı", "artist": "Barış Manço", "url": "https://example.com/v3"},
            ])
            self.assertEqual(stats["enqueued"], 1)
            mgr.clear_finished_jobs()
            self.assertNotIn(jid, mgr._jobs)
            self.assertEqual(len(mgr._jobs), 1)
            mgr.clear_all_jobs()
            self.assertEqual(len(mgr._jobs), 0)

    def test_followed_playlists_db_crud(self):
        url = "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"
        fid = self.db.upsert_followed_playlist(url, "spotify", "Türkçe Rock", "", ["tarkan::simarik"], 1)
        self.assertGreater(fid, 0)
        self.assertTrue(self.db.is_playlist_followed(url))
        rows = self.db.get_followed_playlists()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["known_signatures"], ["tarkan::simarik"])
        self.db.remove_followed_playlist(fid)
        self.assertFalse(self.db.is_playlist_followed(url))

    def test_4_engine_recognition_and_genius_noise_filter(self):
        self.assertTrue(is_genius_editorial_noise("Top 50 Songs of 2025", "Genius"))
        self.assertTrue(is_genius_editorial_noise("Tracklist & Album Art", "Genius Editorial"))
        self.assertFalse(is_genius_editorial_noise("Tamirci Çırağı", "Cem Karaca"))

        with patch("song_recognizer._search_engine_genius", return_value=[
            {"title": "Tamirci Çırağı", "artist": "Cem Karaca", "engine": "Genius", "weight": 1.35}
        ]), patch("song_recognizer._search_engine_lrclib", return_value=[
            {"title": "Tamirci Çırağı", "artist": "Cem Karaca", "duration": 250, "engine": "LRCLIB", "weight": 1.25}
        ]), patch("song_recognizer._search_engine_itunes", return_value=[
            {"title": "Tamirci Çırağı", "artist": "Cem Karaca", "preview_url": "https://audio.itunes/prev.m4a", "engine": "iTunes", "weight": 1.1}
        ]), patch("song_recognizer._search_engine_youtube_lyrics", return_value=[]):
            res = recognize_song_4_engines("gönlümde bir ateş")
            self.assertEqual(len(res), 1)
            self.assertIn("Genius", res[0]["engines"])
            self.assertIn("LRCLIB", res[0]["engines"])
            self.assertIn("iTunes", res[0]["engines"])
            self.assertEqual(res[0]["preview_url"], "https://audio.itunes/prev.m4a")

    def test_discover_view_ui_smoke(self):
        dv = DiscoverViewWidget(self.db)
        dv.resize(900, 620)
        dv.show()
        _APP.processEvents()
        dv._switch_subtab(1)
        dv._switch_subtab(2)
        dv._switch_subtab(3)
        dv._switch_subtab(0)
        dv.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
