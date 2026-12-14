import csv
import itertools
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import numpy as np

import heart_monitor as ui
from pulse_io import demo_samples, Playback, read_csv, Recorder
from pulse_analysis import RealtimeBandpass, estimate_bpm, spectrum, agreement


class PulseTests(unittest.TestCase):
    def test_known_rates(self):
        for bpm in (40, 60, 72, 90, 120, 150, 180):
            with self.subTest(bpm=bpm):
                filt = RealtimeBandpass()
                samples = itertools.islice(demo_samples(bpm), 1100)
                t, y = np.array([(t, filt(adc)) for t, adc, _ in samples])[-801:].T
                self.assertAlmostEqual(estimate_bpm(t, y, 100)[0], bpm, delta=2)
                self.assertAlmostEqual(spectrum(t, y, 100)[2], bpm, delta=.5)

    def test_invalid_signal(self):
        t = np.arange(800) / 100
        self.assertIsNone(spectrum(t, t * 0, 100)[2])
        self.assertIsNone(estimate_bpm(t, t * 0, 100)[0])
        self.assertIsNone(spectrum(t[:350], np.sin(8 * t[:350]), 100)[2])
        self.assertIn("倍頻", agreement(72, 144, 8))

    def test_segments_and_pause(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.csv"
            rec = Recorder(path)
            with rec.file:
                rec.write(10, 400, 0, None, None)
                rec.paused = True
                rec.write(11, 410, 1, None, None)
                rec.paused = False
                rec.write(12, 420, 2, 71, 72)
            with self.assertRaises(FileExistsError):
                Recorder(path)
            rows = read_csv(path)
            self.assertEqual(len(rows), 2)
            self.assertTrue(rows[1][2])
            player = Playback(rows, 0)
            self.assertEqual(len(list(player.due(.001))), 1)
            player.toggle(.002)
            self.assertFalse(list(player.due(10)))
            player.toggle(10)
            self.assertEqual(list(player.due(10.02))[0][1], 420)
            path.write_text("time_s,adc\n0,34\n0,6\n")
            with self.assertRaises(ValueError):
                read_csv(path)

    def test_csv_columns(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "pulse.csv"
            rec = Recorder(path)
            with rec.file:
                rec.write(0, 415, 0, None, None)
                rec.write(.01, 430, .32, 72, 71.8)
            with path.open(newline="", encoding="utf-8") as stream:
                rows = list(csv.reader(stream))
            self.assertEqual(rows[0], ["time_s", "adc", "filtered", "peak_bpm", "fft_bpm", "segment"])
            self.assertEqual(rows[1][3:5], ["", ""])
            self.assertEqual(rows[2], ["0.01", "430", "0.32", "72", "71.8", "0"])


class WindowTests(unittest.TestCase):
    def test_demo_record_replay(self):
        root = ui.tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = ui.HeartMonitor(root, "COM3", demo=True)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "pulse.csv"
            with patch.object(ui.filedialog, "asksaveasfilename", return_value=str(path)):
                app.toggle_record()
            for seconds in (10, 20, 32):
                app.player.start = time.monotonic() - seconds
                app.last_render = app.last_estimate = 0
                app.refresh()
            app.stop_record()
            with path.open() as stream:
                self.assertEqual(list(csv.DictReader(stream))[-1]["peak_bpm"], "72")
            for seconds in range(5, 31, 5):
                app.window.set(seconds)
                app.change_window()
                self.assertEqual(app.ax_filt.get_xlim(), (-seconds, 0))
                self.assertAlmostEqual(len(app.raw_line.get_xdata()), seconds * 100, delta=1)
            app.canvas.draw()
            with patch.object(ui.filedialog, "askopenfilename", return_value=str(path)):
                app.open_csv()
            app.toggle_play()
            app.refresh()
            self.assertFalse(app.samples)
            app.toggle_play()
            app.player.start -= 34
            app.refresh()
            self.assertEqual((app.bpm.get(), app.fft.get()), ("72", "72"))
            self.assertIsNone(app.player.pending)
            app.start_demo()
            self.assertFalse(app.samples)
            # Serial framing, micros rollover and source switching without a USB device.
            board = Mock(in_waiting=128)
            board.read.side_effect = [b"junk\n0,512\n4294962296,501\n5000,50",
                                      b"2\n5000,503\n15000,1024\n15000,504\n"]
            with patch.object(ui.serial, "Serial", return_value=board):
                app.connect()
            app.read_samples(time.monotonic())
            app.read_samples(time.monotonic())
            self.assertEqual([row[1] for row in app.samples], [501, 502, 504])
            self.assertAlmostEqual(app.samples[-1][0], .02)
            app.start_demo()
            board.close.assert_called_once()
