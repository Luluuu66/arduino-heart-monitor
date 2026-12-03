# -*- coding: utf-8 -*-
"""Live pulse waveform and BPM for the Lesson 10 Arduino serial sketch."""
import argparse
from collections import deque
import time
import tkinter as tk
from tkinter import ttk

import numpy as np
import serial
from serial.tools import list_ports
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure


BAUD = 115200
NOMINAL_FS = 100.0
PLOT_SECONDS = 6.0
HR_SECONDS = 8.0
HISTORY_SECONDS = 12.0
BAND_HZ = (0.5, 5.0)
MIN_BPM = 35
MAX_BPM = 190
NO_FINGER_HIGH = 1000
NO_FINGER_LOW = 2
NO_FINGER_SECONDS = 0.4
SETTLE_SECONDS = 1.5
MIN_PEAK_WINDOW_SECONDS = 1.5
MIN_SIGNAL_SPREAD = 0.8


def find_default_port():
    """Return the most likely Arduino serial port, falling back to COM3."""
    ports = list(list_ports.comports())
    if not ports:
        return "COM3"
    keywords = ("arduino", "ch340", "ch910", "cp210", "usb")
    for port in ports:
        desc = (port.description or "").lower()
        if any(keyword in desc for keyword in keywords):
            return port.device
    return ports[0].device


def parse_sample(line):
    try:
        tick, adc = map(int, line.split(b","))
    except ValueError:
        return None
    if 0 <= tick < 2**32 and 0 <= adc <= 1023:
        return tick, adc
    return None


def butter2_bandpass_sos(low_hz, high_hz, fs):
    """Design a 2nd-order Butterworth bandpass filter as 2 biquad sections (SOS)."""
    w1 = 2.0 * fs * np.tan(np.pi * low_hz / fs)
    w2 = 2.0 * fs * np.tan(np.pi * high_hz / fs)
    w0 = np.sqrt(w1 * w2)
    bw = w2 - w1

    # 2nd-order Butterworth lowpass prototype poles in the left half-plane.
    proto = np.array([-1.0 + 1.0j, -1.0 - 1.0j]) / np.sqrt(2.0)
    bp_poles = []
    for pole in proto:
        half = 0.5 * bw * pole
        root = np.sqrt(half * half - w0 * w0)
        bp_poles.append(half + root)
        bp_poles.append(half - root)
    bp_poles = np.asarray(bp_poles)

    # Bilinear transform to digital poles; zeros sit at z = +1 and z = -1.
    z_poles = (2.0 * fs + bp_poles) / (2.0 * fs - bp_poles)
    pos_poles = sorted((p for p in z_poles if p.imag > 0), key=lambda p: p.real)

    sos = np.zeros((2, 6), dtype=float)
    for index, pole in enumerate(pos_poles):
        sos[index] = [1.0, 0.0, -1.0, 1.0, -2.0 * pole.real, abs(pole) ** 2]

    # Normalize passband gain to 1 at the geometric center frequency.
    wc = 2.0 * np.arctan(w0 / (2.0 * fs))
    z = np.exp(1.0j * wc)
    response = 1.0 + 0.0j
    for b0, b1, b2, a0, a1, a2 in sos:
        response *= (b0 + b1 / z + b2 / (z * z)) / (a0 + a1 / z + a2 / (z * z))
    sos[0, :3] /= abs(response)
    return sos


class RealtimeBandpass:
    """Stateful sample-by-sample Butterworth bandpass filter without scipy."""

    def __init__(self, fs=NOMINAL_FS, band=BAND_HZ):
        self.sos = butter2_bandpass_sos(band[0], band[1], fs)
        self.state = None

    def reset(self):
        self.state = None

    def __call__(self, value):
        x = float(value)
        if self.state is None:
            # Initialize Direct Form II Transposed state at steady state for DC input x.
            b0, b1, b2 = self.sos[0, :3]
            self.state = np.array(
                [[-b0 * x, -(b0 + b1) * x], [0.0, 0.0]],
                dtype=float,
            )
        for index in range(2):
            b0, b1, b2, _, a1, a2 = self.sos[index]
            z0, z1 = self.state[index]
            y = b0 * x + z0
            self.state[index, 0] = b1 * x - a1 * y + z1
            self.state[index, 1] = b2 * x - a2 * y
            x = y
        return x


class FingerDetector:
    """Detect finger placement/removal with hysteresis to avoid step transients."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.on = False
        self.since = None
        self.run_out = None
        self.run_in = None

    def update(self, t, adc):
        """Update finger state; return True on the start of a new in-range run."""
        new_in_run = False
        out_of_range = adc >= NO_FINGER_HIGH or adc <= NO_FINGER_LOW
        if out_of_range:
            self.run_in = None
            if self.run_out is None:
                self.run_out = t
            if self.on and t - self.run_out >= NO_FINGER_SECONDS:
                self.on = False
                self.since = None
        else:
            self.run_out = None
            if self.run_in is None:
                self.run_in = t
                new_in_run = not self.on
            if not self.on and t - self.run_in >= NO_FINGER_SECONDS:
                self.on = True
                self.since = self.run_in
        return new_in_run


def find_pulse_peaks(values, fs, min_prominence):
    """Find pulse peaks using prominence and minimum peak spacing (pure NumPy)."""
    n = len(values)
    if n < 3:
        return np.array([], dtype=int)

    # Locate local maxima, handling flat-top plateaus by taking the midpoint.
    candidates = []
    i = 1
    while i < n - 1:
        if values[i] > values[i - 1]:
            if values[i] > values[i + 1]:
                candidates.append(i)
            elif values[i] == values[i + 1]:
                start = i
                while i + 1 < n - 1 and values[i + 1] == values[start]:
                    i += 1
                if values[i] > values[i + 1]:
                    candidates.append((start + i) // 2)
        i += 1

    # Filter candidates by topographic prominence.
    prominent = []
    for peak in candidates:
        level = values[peak]
        left_min = level
        j = peak - 1
        while j >= 0:
            v = values[j]
            if v > level:
                break
            if v < left_min:
                left_min = v
            j -= 1
        right_min = level
        j = peak + 1
        while j < n:
            v = values[j]
            if v > level:
                break
            if v < right_min:
                right_min = v
            j += 1
        if level - max(left_min, right_min) >= min_prominence:
            prominent.append(peak)

    # Enforce minimum spacing, keeping the tallest peaks first.
    min_dist = max(1, int(round(fs * 60.0 / MAX_BPM)))
    kept = []
    for peak in sorted(prominent, key=lambda idx: values[idx], reverse=True):
        if all(abs(peak - existing) >= min_dist for existing in kept):
            kept.append(peak)
    kept.sort()
    return np.asarray(kept, dtype=int)


def estimate_bpm(times, values, fs):
    """Estimate BPM from prominence-filtered peaks using median beat interval."""
    empty = np.array([], dtype=int)
    if len(values) < 3 or (times[-1] - times[0]) < MIN_PEAK_WINDOW_SECONDS:
        return None, "正在偵測脈搏", empty

    spread = float(np.percentile(values, 95) - np.percentile(values, 5))
    if spread < MIN_SIGNAL_SPREAD:
        return None, "脈搏訊號太弱", empty

    peaks = find_pulse_peaks(values, fs, min_prominence=0.30 * spread)
    if len(peaks) < 3:
        return None, "正在偵測脈搏", peaks

    intervals = np.diff(times[peaks])
    valid = intervals[(intervals >= 60.0 / MAX_BPM) & (intervals <= 60.0 / MIN_BPM)]
    if len(valid) < 2:
        return None, "等待連續脈搏", peaks

    median_interval = float(np.median(valid))
    inliers = valid[np.abs(valid - median_interval) <= 0.30 * median_interval]
    if len(inliers) < 2 or len(inliers) < 0.50 * len(valid):
        return None, "波形尚不穩定", peaks

    bpm = 60.0 / float(np.median(inliers))
    return bpm, "已偵測到規律脈搏", peaks


def compute_spectrum(values, fs):
    """Return (freq_hz, magnitude) for 0..BAND_HZ[1] Hz using a windowed FFT."""
    if len(values) < 20:
        return np.array([], dtype=float), np.array([], dtype=float)
    centered = values - float(np.mean(values))
    windowed = centered * np.hanning(len(centered))
    n_fft = max(1024, 1 << (len(windowed) - 1).bit_length())
    freq = np.fft.rfftfreq(n_fft, d=1.0 / fs)
    mag = np.abs(np.fft.rfft(windowed, n=n_fft)) * (2.0 / len(windowed))
    mask = freq <= BAND_HZ[1]
    return freq[mask], mag[mask]


class HeartMonitor:
    def __init__(self, root, port):
        self.root = root
        self.board = None
        self.partial = b""
        self.discard_first = True
        self.samples = deque(maxlen=int(NOMINAL_FS * HISTORY_SECONDS) + 200)
        self.bandpass = RealtimeBandpass()
        self.finger = FingerDetector()
        self.recent_bpms = deque(maxlen=3)
        self.last_tick = None
        self.elapsed = 0.0
        self.last_data_at = 0.0
        self.connect_started = 0.0
        self.last_render = 0.0
        self.last_estimate = 0.0
        self.bpm = tk.StringVar(value="—")
        self.status = tk.StringVar(value="尚未連線")
        self.details = tk.StringVar(value="放上指腹並保持不動，約 4–5 秒即可顯示心率。")
        self.port_name = tk.StringVar(value=port)
        self.build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.connect()
        self.root.after(25, self.refresh)

    def build_ui(self):
        self.root.title("Lesson 10 | 即時心跳監測")
        self.root.geometry("850x740")
        self.root.minsize(620, 560)
        self.root.configure(background="#edf2f5")

        header = tk.Frame(self.root, background="#102b3d", padx=25, pady=14)
        header.pack(fill="x")
        tk.Label(
            header, text="即時心跳監測", bg="#102b3d", fg="#ffffff",
            font=("Microsoft JhengHei UI", 20, "bold"),
        ).pack(anchor="w")
        card = tk.Frame(header, background="#102b3d")
        card.pack(fill="x", pady=(1, 0))
        tk.Label(
            card, textvariable=self.bpm, bg="#102b3d", fg="#56e4c3",
            font=("Segoe UI", 49, "bold"),
        ).pack(side="left")
        tk.Label(
            card, text="BPM", bg="#102b3d", fg="#d5e7f0",
            font=("Segoe UI", 14, "bold"), padx=10,
        ).pack(side="left", anchor="s", pady=14)
        tk.Label(
            card, textvariable=self.status, bg="#102b3d", fg="#ffffff",
            font=("Microsoft JhengHei UI", 12),
        ).pack(side="right", anchor="s", pady=14)

        actions = ttk.Frame(self.root, padding=(15, 9))
        actions.pack(fill="x")
        ttk.Label(actions, text="序列埠").pack(side="left")
        port_field = ttk.Entry(actions, textvariable=self.port_name, width=9)
        port_field.pack(side="left", padx=(7, 7))
        port_field.bind("<Return>", lambda _: self.connect())
        ttk.Button(actions, text="連線／重連", command=self.connect).pack(side="left")

        figure = Figure(figsize=(8, 5.4), facecolor="#edf2f5")
        figure.subplots_adjust(left=0.11, right=0.97, top=0.96, bottom=0.09, hspace=0.45)

        self.ax_raw = figure.add_subplot(3, 1, 1)
        self.ax_filt = figure.add_subplot(3, 1, 2, sharex=self.ax_raw)
        self.ax_spec = figure.add_subplot(3, 1, 3)

        for ax in (self.ax_raw, self.ax_filt, self.ax_spec):
            ax.set_facecolor("#ffffff")
            ax.grid(alpha=0.20)

        self.ax_raw.set(xlim=(-PLOT_SECONDS, 0), ylim=(0, 1023), ylabel="Raw ADC")
        self.ax_raw.tick_params(labelbottom=False)
        self.raw_line, = self.ax_raw.plot([], [], color="#2b6cb0", linewidth=1.3)

        self.ax_filt.set(xlim=(-PLOT_SECONDS, 0), ylim=(-2, 2), xlabel="Time (s)", ylabel="Filtered")
        self.filt_line, = self.ax_filt.plot([], [], color="#00776d", linewidth=1.5)
        self.peak_dots, = self.ax_filt.plot([], [], "o", color="#e05a47", markersize=5)

        self.ax_spec.set(xlim=(0, BAND_HZ[1]), ylim=(0, 1), xlabel="Frequency (Hz)", ylabel="Spectrum")
        self.spec_line, = self.ax_spec.plot([], [], color="#3b5998", linewidth=1.4)
        self.spec_peak, = self.ax_spec.plot([], [], "o", color="#e05a47", markersize=5)

        self.canvas = FigureCanvasTkAgg(figure, master=self.root)
        self.canvas.get_tk_widget().pack(fill="both", expand=True, padx=12)
        ttk.Label(self.root, textvariable=self.details, padding=(18, 9)).pack(fill="x")

    def reset_samples(self):
        self.samples.clear()
        self.bandpass.reset()
        self.finger.reset()
        self.recent_bpms.clear()
        self.bpm.set("—")
        self.last_tick = None
        self.elapsed = 0.0
        self.last_data_at = 0.0
        self.last_estimate = 0.0
        self.raw_line.set_data([], [])
        self.filt_line.set_data([], [])
        self.peak_dots.set_data([], [])
        self.spec_line.set_data([], [])
        self.spec_peak.set_data([], [])
        self.canvas.draw_idle()

    def connect(self):
        if self.board is not None:
            self.board.close()
            self.board = None
        self.reset_samples()
        self.partial = b""
        self.discard_first = True
        self.connect_started = time.monotonic()
        port = self.port_name.get().strip().upper()
        try:
            self.board = serial.Serial(port, BAUD, timeout=0)
        except (serial.SerialException, ValueError):
            self.status.set("無法連線")
            self.details.set(f"無法開啟 {port}。請確認 USB 已接上，並關閉其他序列監控視窗。")
            return
        self.status.set("等待 Arduino 啟動")
        self.details.set(f"{port} · {BAUD} baud · 放上指腹並保持不動。")

    def read_samples(self, now):
        chunk = self.board.read(min(self.board.in_waiting, 8192))
        if not chunk:
            return
        lines = (self.partial + chunk).split(b"\n")
        self.partial = lines.pop()
        if len(self.partial) > 64:
            self.partial = b""
        for line in lines:
            sample = parse_sample(line)
            if sample is None:
                continue
            if self.discard_first:
                # Discard the first line after opening serial in case it was truncated.
                self.discard_first = False
                continue
            tick, adc = sample
            if self.last_tick is not None:
                delta_us = (tick - self.last_tick) % 2**32
                if delta_us == 0:
                    continue
                if delta_us > 1_000_000:
                    self.reset_samples()
                else:
                    self.elapsed += delta_us / 1e6
            self.last_tick = tick
            self.last_data_at = now
            if self.finger.update(self.elapsed, adc):
                # Reset filter on finger contact so the large DC step does not ring.
                self.bandpass.reset()
                self.recent_bpms.clear()
            filtered = self.bandpass(adc)
            self.samples.append((self.elapsed, adc, filtered))

    def refresh(self):
        now = time.monotonic()
        if self.board is not None:
            try:
                self.read_samples(now)
            except (serial.SerialException, OSError):
                self.board.close()
                self.board = None
                self.reset_samples()
                self.status.set("序列埠已中斷")
                self.details.set("請確認 USB 接線後按「連線／重連」。")
            else:
                if now - max(self.connect_started, self.last_data_at) > 3:
                    self.reset_samples()
                    self.status.set("未收到 Arduino 資料")
                    self.details.set("確認 Uno 正在執行 Lesson 10 的 analogread.ino。")
                elif len(self.samples) >= 20 and now - self.last_render >= 0.12:
                    self.draw_waveform(now)
        self.root.after(25, self.refresh)

    def draw_waveform(self, now):
        self.last_render = now
        timestamps, raw, filtered = np.asarray(self.samples, dtype=float).T
        diffs = np.diff(timestamps)
        positive_diffs = diffs[diffs > 0]
        rate = 1.0 / float(np.median(positive_diffs)) if len(positive_diffs) else NOMINAL_FS

        latest_t = timestamps[-1]
        display = timestamps >= latest_t - PLOT_SECONDS
        plot_times = timestamps[display] - latest_t

        raw_vals = raw[display]
        self.raw_line.set_data(plot_times, raw_vals)
        raw_lo, raw_hi = float(raw_vals.min()), float(raw_vals.max())
        raw_margin = max(5.0, 0.12 * (raw_hi - raw_lo))
        self.ax_raw.set_ylim(raw_lo - raw_margin, raw_hi + raw_margin)

        filt_vals = filtered[display]
        self.filt_line.set_data(plot_times, filt_vals)
        filt_lo, filt_hi = float(filt_vals.min()), float(filt_vals.max())
        filt_margin = max(1.0, 0.12 * (filt_hi - filt_lo))
        self.ax_filt.set_ylim(filt_lo - filt_margin, filt_hi + filt_margin)

        if not self.finger.on:
            result, message = None, "請放上手指"
            peak_times = np.array([], dtype=float)
            peak_values = np.array([], dtype=float)
            spec_source = filt_vals
            self.recent_bpms.clear()
        else:
            start_t = max(latest_t - HR_SECONDS, self.finger.since + SETTLE_SECONDS)
            idx = np.flatnonzero(timestamps >= start_t)
            if len(idx) < 3:
                result, message = None, "訊號穩定中…"
                peaks_in_window = np.array([], dtype=int)
            else:
                result, message, peaks_in_window = estimate_bpm(
                    timestamps[idx], filtered[idx], rate
                )
            peak_idx = idx[peaks_in_window] if len(peaks_in_window) else np.array([], dtype=int)
            visible_peaks = peak_idx[timestamps[peak_idx] >= latest_t - PLOT_SECONDS]
            peak_times = timestamps[visible_peaks] - latest_t
            peak_values = filtered[visible_peaks]
            spec_source = filtered[idx] if len(idx) >= 20 else filt_vals

        self.peak_dots.set_data(peak_times, peak_values)

        freq, mag = compute_spectrum(spec_source, rate)
        self.spec_line.set_data(freq, mag)
        if len(mag):
            self.ax_spec.set_ylim(0, max(1.0, float(mag.max()) * 1.15))
            in_band = (freq >= MIN_BPM / 60.0) & (freq <= MAX_BPM / 60.0)
            if self.finger.on and np.any(in_band) and result is not None:
                band_idx = np.flatnonzero(in_band)
                best = band_idx[int(np.argmax(mag[band_idx]))]
                self.spec_peak.set_data([freq[best]], [mag[best]])
            else:
                self.spec_peak.set_data([], [])
        else:
            self.spec_peak.set_data([], [])
        self.canvas.draw_idle()

        if now - self.last_estimate < 0.30:
            return
        self.last_estimate = now
        if result is not None:
            self.recent_bpms.append(result)
            smoothed = int(round(float(np.median(self.recent_bpms))))
            self.bpm.set(str(smoothed))
        else:
            self.recent_bpms.clear()
            self.bpm.set("—")
        self.status.set(message)
        self.details.set(
            f"{self.board.port} · {rate:.0f} Hz · A0 讀值 {round(raw[-1])} / 1023"
            "    ｜    請用指腹輕觸並保持不動"
        )

    def close(self):
        if self.board is not None:
            self.board.close()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=None, help="序列埠（省略時自動偵測，預設 COM3）")
    args = parser.parse_args()
    root = tk.Tk()
    HeartMonitor(root, args.port or find_default_port())
    root.mainloop()


if __name__ == "__main__":
    main()
