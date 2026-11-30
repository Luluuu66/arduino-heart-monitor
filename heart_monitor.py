# -*- coding: utf-8 -*-
"""Live pulse waveform and BPM for the Lesson 10 Arduino serial sketch."""
import argparse
from collections import deque
import time
import tkinter as tk
from tkinter import ttk

import numpy as np
import serial
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure


BAUD = 115200
PLOT_SECONDS = 8
HISTORY_SECONDS = 15
MIN_ANALYSIS_SECONDS = 8
MIN_PULSE_HZ = 0.65
MAX_PULSE_HZ = 3.4


def parse_sample(line):
    try:
        tick, adc = map(int, line.split(b","))
    except ValueError:
        return None
    if 0 <= tick < 2**32 and 0 <= adc <= 1023:
        return tick, adc
    return None


def moving_average(values, seconds, rate):
    width = max(3, (round(seconds * rate) // 2) * 2 + 1)
    padded = np.pad(values, width // 2, mode="reflect")
    return np.convolve(padded, np.ones(width) / width, mode="valid")


def filter_pulse(values, rate):
    # A 25-sample average at 100 Hz cancels the observed 40 Hz component.
    smoothed = moving_average(values, 0.25, rate)
    return smoothed - moving_average(smoothed, 1.5, rate)


def spectral_pulse(values, rate):
    count = max(2048, 2 ** (len(values) - 1).bit_length())
    freq = np.fft.rfftfreq(count, 1 / rate)
    power = abs(np.fft.rfft((values - values.mean()) * np.hanning(len(values)), count)) ** 2
    in_band = (freq >= MIN_PULSE_HZ) & (freq <= MAX_PULSE_HZ)
    band_power = power[in_band]
    strongest = freq[in_band][band_power.argmax()]
    neighborhood = np.abs(freq - strongest) <= 0.20
    concentration = power[neighborhood & in_band].sum() / max(band_power.sum(), 1e-12)
    return strongest, concentration


def estimate_bpm(values, rate):
    # Keep reflected filter edges out of the estimate.
    edge = round(0.80 * rate)
    pulse = values[edge:-edge]
    if len(pulse) < MIN_ANALYSIS_SECONDS * rate:
        return None, "正在收集資料"
    peak_to_peak = np.percentile(pulse, 90) - np.percentile(pulse, 10)
    if peak_to_peak < 0.8:
        return None, "脈搏訊號太弱"

    freq, concentration = spectral_pulse(pulse, rate)
    half = len(pulse) // 2
    early_freq, _ = spectral_pulse(pulse[:half], rate)
    late_freq, _ = spectral_pulse(pulse[half:], rate)
    consistency_hz = max(0.22, freq * 0.15)
    if concentration < 0.43 or max(abs(early_freq - freq), abs(late_freq - freq)) > consistency_hz:
        return None, "波形週期不穩定"

    # Locate one peak per expected cycle. Reject a rate if the peak intervals
    # fail to agree with the periodicity detected in the frequency domain.
    half_period = round(0.43 * rate / freq)
    threshold = np.median(pulse) + 0.20 * peak_to_peak
    peaks = [
        index for index in range(half_period, len(pulse) - half_period)
        if pulse[index] > threshold
        and pulse[index] == max(pulse[index - half_period:index + half_period + 1])
        and pulse[index] > pulse[index - 1]
    ]
    intervals = np.diff(peaks) / rate
    expected = 1 / freq
    inliers = intervals[np.abs(intervals - expected) <= 0.25 * expected]
    if len(inliers) < 4 or len(inliers) < 0.70 * len(intervals):
        return None, "等待連續脈搏"
    return int(round(60 / np.median(inliers))), "已偵測到規律脈搏"


class HeartMonitor:
    def __init__(self, root, port):
        self.root = root
        self.board = None
        self.partial = b""
        self.samples = deque(maxlen=2500)
        self.last_tick = None
        self.elapsed = 0.0
        self.last_data_at = 0.0
        self.connect_started = 0.0
        self.last_render = 0.0
        self.last_estimate = 0.0
        self.show_raw = tk.BooleanVar()
        self.bpm = tk.StringVar(value="—")
        self.status = tk.StringVar(value="尚未連線")
        self.details = tk.StringVar(value="放上指腹並保持不動，等候約 10 秒。")
        self.port_name = tk.StringVar(value=port)
        self.build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.connect()
        self.root.after(25, self.refresh)

    def build_ui(self):
        self.root.title("Lesson 10 | 即時心跳監測")
        self.root.geometry("850x610")
        self.root.minsize(620, 460)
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

        actions = ttk.Frame(self.root, padding=(15, 11))
        actions.pack(fill="x")
        ttk.Label(actions, text="序列埠").pack(side="left")
        port_field = ttk.Entry(actions, textvariable=self.port_name, width=9)
        port_field.pack(side="left", padx=(7, 7))
        port_field.bind("<Return>", lambda _: self.connect())
        ttk.Button(actions, text="連線／重連", command=self.connect).pack(side="left")
        ttk.Checkbutton(actions, text="顯示原始訊號", variable=self.show_raw).pack(side="right")

        figure = Figure(figsize=(8, 3.8), facecolor="#edf2f5")
        figure.subplots_adjust(left=0.11, right=0.97, top=0.92, bottom=0.14)
        self.axes = figure.add_subplot()
        self.axes.set_facecolor("#ffffff")
        self.axes.set(xlim=(-PLOT_SECONDS, 0), ylim=(-2, 2), xlabel="Time (s)", ylabel="Filtered ADC")
        self.axes.grid(alpha=0.20)
        self.line, = self.axes.plot([], [], color="#00776d", linewidth=1.6)
        self.canvas = FigureCanvasTkAgg(figure, master=self.root)
        self.canvas.get_tk_widget().pack(fill="both", expand=True, padx=12)
        ttk.Label(self.root, textvariable=self.details, padding=(18, 9)).pack(fill="x")

    def reset_samples(self):
        self.samples.clear()
        self.bpm.set("—")
        self.last_tick = None
        self.elapsed = 0.0
        self.last_data_at = 0.0
        self.last_estimate = 0.0
        self.line.set_data([], [])
        self.canvas.draw_idle()

    def connect(self):
        if self.board is not None:
            self.board.close()
            self.board = None
        self.reset_samples()
        self.partial = b""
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
            tick, adc = sample
            if self.last_tick is not None:
                delta_us = (tick - self.last_tick) % 2**32
                if delta_us == 0:
                    continue
                if delta_us > 100_000:
                    self.reset_samples()
                else:
                    self.elapsed += delta_us / 1e6
            self.last_tick = tick
            self.last_data_at = now
            self.samples.append((self.elapsed, adc))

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
        timestamp, raw = np.asarray(self.samples, dtype=float).T
        rate = 1 / np.median(np.diff(timestamp))
        uniform_time = timestamp[-1] + np.arange(-int(min(timestamp[-1] - timestamp[0], HISTORY_SECONDS) * rate), 1) / rate
        adc = np.interp(uniform_time, timestamp, raw)
        pulse = filter_pulse(adc, rate)
        display = uniform_time >= uniform_time[-1] - PLOT_SECONDS
        use_raw = self.show_raw.get()
        values = (adc if use_raw else pulse)[display]
        self.line.set_data(uniform_time[display] - uniform_time[-1], values)
        self.axes.set_ylabel("Raw ADC" if use_raw else "Filtered ADC")
        bottom, top = float(values.min()), float(values.max())
        margin = max(1.0, 0.12 * (top - bottom))
        self.axes.set_ylim(bottom - margin, top + margin)
        self.canvas.draw_idle()

        if now - self.last_estimate < 0.55:
            return
        self.last_estimate = now
        latest = adc[uniform_time >= uniform_time[-1] - 2]
        if np.mean((latest <= 2) | (latest >= 1021)) >= 0.9:
            result, message = None, "ADC 接近飽和"
        else:
            result, message = estimate_bpm(pulse, rate)
        self.bpm.set(str(result) if result is not None else "—")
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
    parser.add_argument("--port", default="COM3")
    args = parser.parse_args()
    root = tk.Tk()
    HeartMonitor(root, args.port)
    root.mainloop()


if __name__ == "__main__":
    main()
