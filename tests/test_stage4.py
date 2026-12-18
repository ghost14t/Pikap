import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication

import remote_server
from remote_server import RemoteControlServer, HTML_TEMPLATE
from db import Database
from downloader import secure_http_get


_APP = QApplication.instance() or QApplication([])


class Stage4Tests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Database(app_dir=Path(self._tmp.name))

    def tearDown(self):
        try:
            self.db.close()
        except Exception:
            pass
        self._tmp.cleanup()

    def test_no_innerhtml_xss_protection_in_remote_template(self):
        self.assertNotIn("innerHTML", HTML_TEMPLATE)
        self.assertIn("createElement", HTML_TEMPLATE)
        self.assertIn("textContent", HTML_TEMPLATE)

    def test_remote_server_security_and_pikap_jam_api(self):
        srv = RemoteControlServer(port=18945)
        self.assertFalse(srv.is_running())
        self.assertTrue(srv.start())
        try:
            self.assertEqual(len(srv.token), 8)
            srv.update_library_cache([
                {"id": 10, "title": "Şarkı Bir", "artist": "Tarkan", "album": "Karma", "duration": 210},
                {"id": 11, "title": "İkinci Parça", "artist": "Sezen Aksu", "album": "Gülümse", "duration": 240},
            ])
            srv.update_queue_cache([{"id": 10, "title": "Şarkı Bir", "artist": "Tarkan"}])

            base = f"http://127.0.0.1:{srv.port}"

            # 1. Token olmadan 401 + güvenlik başlıkları + wildcard CORS yok
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(base + "/api/status", timeout=3)
            self.assertEqual(ctx.exception.code, 401)
            hdrs = ctx.exception.headers
            self.assertEqual(hdrs.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(hdrs.get("X-Frame-Options"), "DENY")
            self.assertEqual(hdrs.get("Referrer-Policy"), "no-referrer")
            self.assertEqual(hdrs.get("Cache-Control"), "no-store")
            self.assertNotEqual(hdrs.get("Access-Control-Allow-Origin"), "*")

            # 2. Hatalı token -> 401
            with self.assertRaises(urllib.error.HTTPError) as ctx2:
                urllib.request.urlopen(base + "/api/status?t=WRONGTOK", timeout=3)
            self.assertEqual(ctx2.exception.code, 401)

            # 3. Geçerli token ile Türkçe UTF-8 /api/library?q=şarkı
            q = urllib.parse.quote("şarkı")
            with urllib.request.urlopen(f"{base}/api/library?q={q}&t={srv.token}", timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(len(data["songs"]), 1)
                self.assertEqual(data["songs"][0]["id"], 10)

            # 4. GET /api/queue
            with urllib.request.urlopen(f"{base}/api/queue?t={srv.token}", timeout=3) as resp:
                qdata = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(len(qdata["queue"]), 1)

            # 5. POST /api/queue?songId=11
            received_ids = []
            srv.bridge.enqueue_song_requested.connect(lambda sid: received_ids.append(sid))
            req = urllib.request.Request(f"{base}/api/queue?songId=11&t={srv.token}", method="POST", data=b"")
            with urllib.request.urlopen(req, timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                res_q = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(res_q["songId"], 11)
        finally:
            srv.stop()

        # SO_REUSEADDR hızlı yeniden başlatma
        self.assertTrue(srv.start())
        srv.stop()

    def test_malicious_uri_schemes_rejected(self):
        for bad_url in ["javascript:alert(1)", "file:///C:/Windows/win.ini", "data:text/plain,abc"]:
            with self.assertRaises(ValueError):
                secure_http_get(bad_url)

    def test_db_foreign_keys_cascade_and_multithreaded_concurrency(self):
        fp = Path(self._tmp.name) / "track_fk.mp3"
        fp.write_bytes(b"ID3")
        sid = self.db.add_song("FK Test", "Artist", "Album", 120, str(fp), fp.name, 3)
        self.assertIsNotNone(sid)
        # Çift dosya eklemede None döner (IntegrityError koruması)
        dup_sid = self.db.add_song("FK Test", "Artist", "Album", 120, str(fp), fp.name, 3)
        self.assertIsNone(dup_sid)

        pid = self.db.create_playlist("Silinecek Liste")
        self.db.add_song_to_playlist(pid, sid)
        self.assertEqual(len(self.db.get_playlist_songs(pid)), 1)
        self.db.delete_playlist(pid)
        with self.db._get_connection() as conn:
            fk_on = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
            self.assertEqual(fk_on, 1)
            cnt = conn.execute("SELECT COUNT(*) FROM playlist_songs WHERE playlist_id = ?;", (pid,)).fetchone()[0]
            self.assertEqual(cnt, 0)

        # Çok iş parçacıklı eşzamanlı okuma/yazma testi
        errors = []

        def worker(idx):
            try:
                for j in range(15):
                    self.db.set_setting(f"k_{idx}_{j}", "val")
                    _ = self.db.get_songs()
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
