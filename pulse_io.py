"""Timed demo, CSV recording and replay, independent of the GUI."""
import csv
import math
import random

from pulse_analysis import NOMINAL_FS


def demo_samples(bpm=72):
    rng = random.Random(42)
    i = 0
    while True:
        t = i / NOMINAL_FS
        phase = (t * bpm / 60) % 1
        pulse = 60 * math.exp(-((phase - .28) / .11)**2)
        pulse += 12 * math.exp(-((phase - .58) / .10)**2)
        adc = 520 + 25 * math.sin(.2 * math.pi * t) + pulse + rng.gauss(0, 2)
        yield t, round(adc), False
        i += 1


class Playback:
    def __init__(self, samples, now):
        self.samples = iter(samples)
        self.pending = next(self.samples, None)
        self.start = now
        self.paused_at = None

    def toggle(self, now):
        if self.paused_at is None:
            self.paused_at = now
        else:
            self.start += now - self.paused_at
            self.paused_at = None

    def due(self, now):
        if self.paused_at is not None:
            return
        while self.pending is not None and self.pending[0] <= now - self.start:
            yield self.pending
            self.pending = next(self.samples, None)


class Recorder:
    def __init__(self, path):
        self.file = open(path, "x", newline="", encoding="utf-8")
        self.writer = csv.writer(self.file)
        try:
            self.writer.writerow(("time_s", "adc", "filtered", "peak_bpm", "fft_bpm", "segment"))
        except OSError:
            self.file.close()
            raise
        self.paused = False
        self.segment = 0
        self.origin = None
        self.last = None
        self.count = 0

    def write(self, t, adc, filtered, peak, fft):
        if self.paused:
            return
        if self.origin is None:
            self.origin = t
        if self.last is not None and t - self.last > .03:
            self.segment += 1
        self.last = t
        self.writer.writerow((round(t - self.origin, 6), adc, round(filtered, 6),
                              peak, fft, self.segment))
        self.count += 1
        if self.count % 100 == 0:
            self.file.flush()


def read_csv(path):
    rows = []
    offset = 0
    with open(path, newline="", encoding="utf-8-sig") as stream:
        for i, row in enumerate(csv.DictReader(stream), 2):
            try:
                t, adc = float(row["time_s"]), int(row["adc"])
                segment = int(row.get("segment", 0))
                if not math.isfinite(t) or not 0 <= adc <= 1023 or (rows and t <= last):
                    raise ValueError
            except (TypeError, KeyError, ValueError) as exc:
                raise ValueError(f"第 {i} 列時間或 ADC 無效，請使用本程式錄製的 CSV") from exc
            split = bool(rows) and (segment != previous or t - last > .03)
            if not rows:
                offset = t
            elif split:
                offset += t - last - 1 / NOMINAL_FS
            rows.append((t - offset, adc, split))
            last, previous = t, segment
    if len(rows) < 2:
        raise ValueError("至少需要兩筆 time_s、adc 資料")
    return rows
