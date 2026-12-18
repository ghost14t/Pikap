import os
import sys
import random
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, r"C:\Users\ademu\.gemini\antigravity\scratch\pikap")

import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QColor

_APP = QApplication.instance() or QApplication([])

from db import Database
from player import PlayerController, RepeatMode
from ambience_synth import AmbienceSynthesizer
from ui.dj_studio_dialog import DJStudioDialog, TrackTrimDialog
from ui.bottom_player import BottomPlayerBar


class TestStage2HiFiAudioEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(app_dir=Path(self.tmp.name))
        self.player = PlayerController()
        self.player.set_database(self.db)

    def tearDown(self):
        self.player.stop()
        self.tmp.cleanup()

    def test_logarithmic_volume_and_mute_property(self):
        prev = -1.0
        for v in range(0, 101, 5):
            self.player.set_muted(False)
            self.player.set_volume(v)
            g = self.player._linear_gain_for_slider(v)
            self.assertGreaterEqual(g, prev)
            prev = g
            # When muted, volume MUST always be 0.0
            self.player.set_muted(True)
            self.player.set_volume(v)
            self.assertEqual(self.player.audio_output.volume(), 0.0)
            self.assertEqual(self.player._linear_gain_for_slider(v), 0.0)

    def test_spotify_punch_and_studio_dsp_filter_graph(self):
        self.player.set_equalizer(True, [4, 3, 1, 0, -1, 1, 2, 3, 4, 2])
        self.player.set_studio_dsp(
            punch_enabled=True,
            karaoke_enabled=True,
            spatial_enabled=True,
            skip_silence_enabled=True,
            bass_db=4.0,
            vocal_db=-2.0,
            treble_db=3.0,
        )
        is_fc, spec = self.player._build_ffmpeg_filter_graph(self.player._eq_gains)
        self.assertTrue(is_fc)
        self.assertIn("volume=-2.0dB", spec)
        self.assertIn("asplit=3", spec)
        self.assertIn("lowpass=f=220", spec)
        self.assertIn("highpass=f=3600", spec)
        self.assertIn("equalizer=f=1120:t=h:w=3250:g=-10.5", spec)
        self.assertIn("stereotools", spec)
        self.assertIn("silenceremove", spec)
        self.assertIn("alimiter=limit=0.97", spec)

    def test_ambience_synthesizer_zero_file_pcm(self):
        synth = AmbienceSynthesizer()
        synth.set_volume(60)
        synth.set_mode("off")
        off_pcm = synth._dev.synthesize_samples(1024)
        self.assertTrue(np.all(off_pcm == 0.0))

        synth.set_mode("rain")
        rain_pcm = synth._dev.synthesize_samples(4096)
        self.assertGreater(float(np.std(rain_pcm)), 0.001)
        self.assertLessEqual(float(np.max(np.abs(rain_pcm))), 0.95)

        synth.set_mode("vinyl")
        vinyl_pcm = synth._dev.synthesize_samples(4096)
        self.assertGreater(float(np.std(vinyl_pcm)), 0.0005)
        self.assertLessEqual(float(np.max(np.abs(vinyl_pcm))), 0.95)

    def test_track_trim_and_device_profile_db(self):
        fp = self.db.library_dir / "trim_test.mp3"
        fp.write_bytes(b"ID3" + b"\x00" * 32)
        sid = self.db.add_song("Trim Song", "Artist", "Alb", 240000, str(fp), fp.name, 35)
        self.assertIsNotNone(sid)
        self.db.set_track_trim(sid, 15000, 210000)
        self.assertEqual(self.db.get_track_trim(sid), (15000, 210000))

        # Cascade delete removes trim
        self.db.delete_song(sid, remove_file=True)
        self.assertEqual(self.db.get_track_trim(sid), (0, 0))

        # Per-device audio profile
        self.db.save_device_audio_profile(
            "dev_bt_1", "Sony WH-1000XM5",
            True, "Club Bass", [6, 5, 3, 1, 0, 1, 2, 3, 4, 3],
            True, 4.5, 1.0, 2.5
        )
        prof = self.db.get_device_audio_profile("dev_bt_1")
        self.assertIsNotNone(prof)
        self.assertEqual(prof["device_name"], "Sony WH-1000XM5")
        self.assertEqual(prof["eq_gains"][0], 6)
        self.assertEqual(prof["punch_enabled"], 1)

    def test_queue_state_machine_500_step_fuzz(self):
        rng = random.Random(42)
        songs = [
            {"id": i, "title": f"Song {i}", "artist": f"Artist {i % 5}", "file_path": ""}
            for i in range(1, 21)
        ]
        self.player.set_playlist(songs, start_song_id=1)

        for _ in range(500):
            op = rng.choice(["add_next", "add_end", "move", "remove", "clear", "shuffle", "repeat", "ab"])
            if op == "add_next":
                self.player.add_to_queue(rng.choice(songs), play_next=True)
            elif op == "add_end":
                self.player.add_to_queue(rng.choice(songs), play_next=False)
            elif op == "move":
                q = self.player.get_queue()
                if len(q) >= 2:
                    self.player.move_queue_item(rng.randrange(len(q)), rng.randrange(len(q)))
            elif op == "remove":
                q = self.player.get_queue()
                if q:
                    self.player.remove_from_queue(rng.randrange(len(q)))
            elif op == "clear":
                if rng.random() < 0.15:
                    self.player.clear_queue()
            elif op == "shuffle":
                self.player.toggle_shuffle()
                self.assertEqual(len(self.player._play_order), len(songs))
            elif op == "repeat":
                self.player.cycle_repeat_mode()
            elif op == "ab":
                self.player.toggle_ab_point()

        self.assertIn(self.player._repeat_mode, (RepeatMode.OFF, RepeatMode.ALL, RepeatMode.ONE))

    def test_stage2_ui_dialogs_and_sleep_pill(self):
        dj = DJStudioDialog({"bass_db": 3.5, "punch_enabled": True, "tempo": 1.05, "crossfade": 4}, QColor("#FF4D5E"))
        dj._apply_preset("Club Bass")
        self.assertEqual(dj.sl_bass.value(), 75)
        dj.close()

        td = TrackTrimDialog({"id": 1, "title": "Test", "artist": "Art", "duration": 180000}, 10000, 150000)
        self.assertEqual(td.sp_start.value(), 10)
        self.assertEqual(td.sp_end.value(), 150)
        td.close()

        bar = BottomPlayerBar()
        bar.set_sleep_countdown(125)
        self.assertEqual(bar.lbl_sleep_cd.text(), "02:05")
        bar.set_sleep_countdown(0)
        bar.set_private_session_ui(True)
        bar.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
