import os
import sys
import time
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QColor

from db import Database, tr_sort_key
from tagger import (
    _parse_lrc_text,
    parse_enhanced_lrc_words,
    get_track_lyrics,
    _fix_legacy_encoding,
)
from smart_search_parser import parse_natural_search_command, execute_natural_search
from ui.home_view import make_playlist_collage_pixmap, HomeLayoutDialog
from ui.track_delegate import AZFastScroller
from ui.share_card_dialog import ShareCardDialog


_APP = QApplication.instance() or QApplication([])


class Stage3Tests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test.db"
        self.db = Database(app_dir=Path(self._tmp.name))

    def tearDown(self):
        try:
            self.db.close()
        except Exception:
            pass
        self._tmp.cleanup()

    def _add_dummy_song(self, title, artist="Sanatçı", album="Albüm", year=1995, genre="Rock", fav=0, plays=0):
        fp = Path(self._tmp.name) / f"{title}_{artist}_{len(self.db.get_songs())}.mp3"
        fp.write_bytes(b"ID3test")
        sid = self.db.add_song(
            title=title,
            artist=artist,
            album=album,
            duration=180,
            file_path=str(fp),
            original_name=fp.name,
            file_size=7,
            year=year,
            genre=genre,
        )
        if fav:
            self.db.toggle_favorite(sid)
        for _ in range(plays):
            self.db.record_song_played(sid)
        return sid, str(fp)

    def test_home_layout_store_rename_and_toggle(self):
        cfg = self.db.get_home_layout_config()
        self.assertGreaterEqual(len(cfg), 8)
        cfg[0]["visible"] = False
        cfg[1]["title_tr"] = "Özel Başlığım"
        self.db.save_home_layout_config(cfg)
        loaded = self.db.get_home_layout_config()
        self.assertFalse(loaded[0]["visible"])
        self.assertEqual(loaded[1]["title_tr"], "Özel Başlığım")

    def test_pinned_playlists_max_4_and_collage(self):
        pids = [self.db.create_playlist(f"PL {i}") for i in range(6)]
        for i in range(4):
            self.assertTrue(self.db.toggle_playlist_pinned(pids[i]))
        # 5. pin max 4 limitine takılmalı (False döner)
        self.assertFalse(self.db.toggle_playlist_pinned(pids[4]))
        pinned = self.db.get_pinned_playlists()
        self.assertEqual(len(pinned), 4)

        # 2x2 kolaj testi
        img_paths = []
        for idx in range(4):
            p = str(Path(self._tmp.name) / f"c{idx}.png")
            img = QImage(40, 40, QImage.Format.Format_ARGB32)
            img.fill(0xFF336699 + idx * 1000)
            img.save(p)
            img_paths.append(p)
        pm = make_playlist_collage_pixmap(img_paths, size=120)
        self.assertFalse(pm.isNull())
        self.assertEqual(pm.width(), 120)
        self.assertEqual(pm.height(), 120)

    def test_json_and_m3u8_round_trip(self):
        s1, fp1 = self._add_dummy_song("Bir Şarkı", "Tarkan", "Aacayipsin", year=1994, fav=1, plays=3)
        s2, fp2 = self._add_dummy_song("İkinci Şarkı", "Sezen Aksu", "Gülümse", year=1991)
        pid = self.db.create_playlist("Türkçe Pop")
        self.db.add_song_to_playlist(pid, s1)
        self.db.add_song_to_playlist(pid, s2)
        self.db.set_setting("accent_color", "#FF2D55")

        json_path = str(Path(self._tmp.name) / "backup.json")
        self.assertTrue(self.db.export_json_backup(json_path))
        self.assertTrue(os.path.exists(json_path))

        # Başka temiz DB'ye (veya ayar değiştirip aynı DB'ye) geri yükle
        self.db.set_setting("accent_color", "#000000")
        res = self.db.import_json_backup(json_path)
        self.assertGreaterEqual(res.get("songs_updated", 0), 2)
        self.assertEqual(self.db.get_setting("accent_color"), "#FF2D55")

        m3u_path = str(Path(self._tmp.name) / "list.m3u8")
        self.assertTrue(self.db.export_m3u(pid, m3u_path))
        new_pid, added = self.db.import_m3u(m3u_path, "İçe Aktarılan")
        self.assertEqual(added, 2)
        self.assertEqual(len(self.db.get_playlist_songs(new_pid)), 2)

    def test_natural_language_search(self):
        self._add_dummy_song("Favori Parça", "Duman", year=2002, genre="Rock", fav=1, plays=5)
        self._add_dummy_song("Doksanlar Hit", "Mustafa Sandal", year=1996, genre="Pop", plays=2)
        self._add_dummy_song("Sakin Akustik", "Pinhani", year=2006, genre="Acoustic Rock", plays=10)

        self.assertIsNotNone(parse_natural_search_command("favorilerimi çal"))
        res_fav = execute_natural_search(self.db, "favorilerimi çal")
        self.assertEqual(len(res_fav["songs"]), 1)

        res_90 = execute_natural_search(self.db, "90'lar")
        self.assertTrue(any(s["title"] == "Doksanlar Hit" for s in res_90["songs"]))

        res_top = execute_natural_search(self.db, "en çok dinlediğim 10 şarkı")
        self.assertEqual(res_top["songs"][0]["title"], "Sakin Akustik")

        res_rock = execute_natural_search(self.db, "sakin rock")
        self.assertGreaterEqual(len(res_rock["songs"]), 1)

    def test_enhanced_lrc_bom_cp1254_and_fuzz(self):
        raw_enhanced = "\ufeff[00:12.50]<00:12.50>Güneş <00:13.10>doğdu <00:13.80>şehirde\n[00:18.00]İkinci satır"
        synced, lines = _parse_lrc_text(raw_enhanced)
        self.assertTrue(synced)
        self.assertEqual(lines[0][1], "Güneş doğdu şehirde")
        words = parse_enhanced_lrc_words("<00:12.50>Güneş <00:13.10>doğdu")
        self.assertEqual(len(words), 2)
        self.assertEqual(words[0][0], 12500)
        self.assertEqual(words[0][1], "Güneş")

        # CP1254 .lrc okuma
        mp3 = Path(self._tmp.name) / "cp1254_test.mp3"
        mp3.write_bytes(b"ID3")
        lrc = mp3.with_suffix(".lrc")
        lrc.write_bytes("[00:05.00]Şarkı sözü ğüşöçİı\n".encode("cp1254"))
        ok, parsed = get_track_lyrics(str(mp3))
        self.assertTrue(ok)
        self.assertIn("ğüşöçİı", parsed[0][1])

        # Mojibake onarımı
        self.assertIn("Ş", _fix_legacy_encoding("Þarký"))

        # Bozuk veri fuzzing
        for garbage in ["", "\x00\xff[bad", "[99:99.9999]<><>", "plain\nlines\nonly"]:
            s, l = _parse_lrc_text(garbage)
            self.assertIsInstance(l, list)

    def test_turkish_sort_5000_performance_and_unfiltered_library(self):
        words = ["Çiçek", "Ceviz", "Şarkı", "Sabah", "İzmir", "Iğdır", "Üzüm", "Uzak", "Ömür", "Okul", "Ğ", "Gül"]
        sorted_w = sorted(words, key=tr_sort_key)
        self.assertLess(sorted_w.index("Ceviz"), sorted_w.index("Çiçek"))
        self.assertLess(sorted_w.index("Iğdır"), sorted_w.index("İzmir"))
        self.assertLess(sorted_w.index("Sabah"), sorted_w.index("Şarkı"))

        dataset = [(f"Şarkı {i % 97} {words[i % len(words)]}", f"Sanatçı {i % 50}") for i in range(5000)]
        t0 = time.perf_counter()
        _ = sorted(dataset, key=lambda x: tr_sort_key(x[0]))
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 2.5)

        # Filtresiz all_songs ayrımı
        self._add_dummy_song("Alpha", "A")
        self._add_dummy_song("Beta", "B")
        self.assertEqual(len(self.db.get_songs(query="Alpha")), 1)
        self.assertEqual(len(self.db.get_songs()), 2)

    def test_ui_widgets_smoke(self):
        az = AZFastScroller()
        az.set_accent_color("#FA243C")
        dlg = HomeLayoutDialog(self.db.get_home_layout_config())
        self.assertGreaterEqual(len(dlg._rows), 8)
        sc = ShareCardDialog({
            "title": "Test Song",
            "artist": "Test Artist",
            "album": "Test Album",
            "bitrate": 320,
            "file_path": "test.flac",
        }, QColor("#FA243C"))
        self.assertIsNotNone(sc.card_widget)


if __name__ == "__main__":
    unittest.main(verbosity=2)
