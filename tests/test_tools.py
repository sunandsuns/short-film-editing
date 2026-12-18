"""Offline acceptance tests using generated video and sound only."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "skills" / "short-film-editing" / "scripts"
sys.path.insert(0, str(TOOLS))

from _media import run, seconds
from cutcheck import frame_stats, audio_stats
from review_reel import make_plan
import numpy as np


class MediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.film = cls.root / "测试 clip.mkv"
        cls.silent = cls.root / "portrait.mkv"
        run(["-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:d=6",
             "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=6",
             "-vf", "select='not(between(n,75,81))',fps=24",
             "-af", "volume=enable='between(t,3.1,3.5)':volume=0",
             "-c:v", "ffv1", "-c:a", "pcm_s16le", cls.film])
        run(["-f", "lavfi", "-i", "testsrc2=size=180x320:rate=25:d=2",
             "-c:v", "ffv1", cls.silent])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cli(self, tool, *args, ok=True):
        p = subprocess.run([sys.executable, str(TOOLS / (tool + ".py")), *map(str, args)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p

    def test_detection_and_source_time(self):
        dest = self.root / "analysis"
        self.cli("cutcheck", self.film, "--out", dest, "--at", "0.2", "--at", "00:03.25",
                 "--radius", "1", "--decode")
        doc = json.loads((dest / "report.json").read_text())
        self.assertEqual(doc["decoded_frames"], 144)
        self.assertEqual(doc["windows"][0]["flags"], [])
        window = doc["windows"][1]
        self.assertTrue((dest / window["sheet"]).exists())
        self.assertEqual(len(window["frames"]), 48)
        self.assertAlmostEqual(window["frames"][0]["time"], 2.25, places=3)
        flags = window["flags"]
        held = [e for e in flags if e["kind"] == "low_motion"]
        self.assertEqual(len(held), 7)
        self.assertAlmostEqual(held[0]["time"], 3.125, places=3)
        quiet = [e for e in flags if e["kind"] == "quiet"]
        self.assertEqual(len(quiet), 1)
        self.assertAlmostEqual(quiet[0]["start"], 3.1, delta=.03)
        self.assertAlmostEqual(quiet[0]["end"], 3.5, delta=.03)
        self.assertFalse(any(e["kind"] == "audio_pts_step" for e in flags))

    def test_no_sound_and_no_overwrite(self):
        dest = self.root / "silent"
        args = [self.silent, "--out", dest, "--at", "1.9"]
        self.cli("cutcheck", *args)
        report = (dest / "report.json").read_bytes()
        self.assertIn(b"no_audio_stream", report)
        self.cli("cutcheck", *args, ok=False)
        self.assertEqual((dest / "report.json").read_bytes(), report)

    def test_reel_map_and_sound(self):
        out = self.root / "reel"
        self.cli("review_reel", self.film, "--range", "0.25-1.25", "--range", "2.5-4.5",
                 "--out", out, "--fps", 48)
        info = json.loads((out / "map.json").read_text())
        self.assertEqual(info["frames"], 144)
        self.assertEqual(info["ranges"][1]["preview_start"], 1)
        self.assertTrue(info["audio"])
        # The silence in the later excerpt must survive at its new time.
        qa = self.root / "reel-qa"
        self.cli("cutcheck", out / "preview.mp4", "--out", qa, "--at", 1.8, "--radius", .48)
        flags = json.loads((qa / "report.json").read_text())["windows"][0]["flags"]
        quiet = next(e for e in flags if e["kind"] == "quiet")
        self.assertAlmostEqual(quiet["start"], 1.6, delta=.05)

    def test_portrait_and_no_sound_reel(self):
        out = self.root / "reel-no-audio"
        self.cli("review_reel", self.silent, "--range", "0-1.5", "--out", out, "--fps", 25)
        info = json.loads((out / "map.json").read_text())
        self.assertFalse(info["audio"])
        self.assertEqual(info["frames"], 38)

    def test_batch_with_reused_filename(self):
        folder = self.root / "batch"
        folder.mkdir()
        one = folder / "take.mov"
        one.write_bytes(b"first")
        manifest = self.root / "inventory.json"
        self.cli("sources", "freeze", folder, manifest)
        self.cli("sources", "verify", folder, manifest)
        one.write_bytes(b"other")
        delta = self.cli("sources", "verify", folder, manifest, ok=False)
        self.assertEqual(json.loads(delta.stdout)["changed"], ["take.mov"])
        self.cli("sources", "freeze", folder, manifest, ok=False)

    def test_time_and_invalid_ranges(self):
        self.assertAlmostEqual(seconds("01:03:04.5"), 3784.5)
        for bad in ["-2", "00:60", "00:01:00:08", "nan"]:
            with self.assertRaises(argparse.ArgumentTypeError):
                seconds(bad)
        with self.assertRaises(ValueError):
            make_plan([(1, 7)], 24, 5)
        self.cli("cutcheck", self.film, "--at", 10, "--out", self.root / "invalid", ok=False)

    def test_irregular_presentation_and_audio_steps(self):
        frames = np.arange(5, dtype=np.uint8).reshape(5, 1, 1)
        _, _, flags = frame_stats([0, .04, .08, .19, .23], frames, .20)
        self.assertEqual([x["kind"] for x in flags], ["pts_step"])
        log = ("\n".join(f"ashowinfo pts:{x} pts_time:0 rate:48000 nb_samples:960"
                         for x in (0, 20000, 120000)))
        self.assertEqual(audio_stats(log, 0, .14, .12)[0]["kind"], "audio_pts_step")


if __name__ == "__main__":
    unittest.main()
