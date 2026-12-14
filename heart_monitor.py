# -*- coding: utf-8 -*-
"""Live pulse waveform and BPM for the Lesson 10 Arduino serial sketch."""
import argparse
import csv
from collections import deque
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from pathlib import Path

import numpy as np
import serial
from serial.tools import list_ports
from monitor_view import build_view
from pulse_analysis import (NOMINAL_FS, HR_SECONDS, SETTLE_SECONDS,
                            FingerDetector, RealtimeBandpass, estimate_bpm,
                            spectrum, agreement)
from pulse_io import Playback, Recorder, demo_samples, read_csv


BAUD = 115200
PLOT_SECONDS = 10
HISTORY_SECONDS = 30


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


class HeartMonitor:
    def __init__(self, root, port, demo=False):
        self.root = root
        self.board = None
        self.player = self.recorder = None
        self.source = tk.StringVar(value="Arduino")
        self.window = tk.IntVar(value=PLOT_SECONDS)
        self.fft = tk.StringVar(value="—")
        self.estimates = (None, None)
        self.record_status = tk.StringVar(value="未錄製")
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
        build_view(self)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        if demo:
            self.start_demo()
        else:
            self.connect()
        self.root.after(25, self.refresh)

    def change_window(self, event=None):
        self.ax_raw.set_xlim(-self.window.get(), 0)
        if len(self.samples) >= 20:
            self.draw_waveform(time.monotonic())
        self.canvas.draw_idle()

    def save_plot(self):
        path = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG", "*.png")])
        if path:
            try:
                self.canvas.figure.savefig(path, dpi=160)
            except (OSError, ValueError) as exc:
                messagebox.showerror("匯出失敗", str(exc))

    def toggle_record(self):
        if self.recorder:
            self.stop_record()
            return
        if self.board is None and (self.player is None or self.player.pending is None):
            messagebox.showinfo("尚無來源", "請先連線或啟動 Demo。")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")],
                                            initialfile=time.strftime("pulse_%Y%m%d_%H%M%S.csv"))
        if not path:
            return
        try:
            self.recorder = Recorder(path)
        except OSError as exc:
            messagebox.showerror("無法建立錄製檔，請選新檔名", str(exc))
            return
        self.record_btn.configure(text="停止並儲存")
        self.pause_rec.configure(state="normal")
        self.record_status.set("● 錄製中  " + Path(path).name[:32])

    def toggle_pause(self):
        rec = self.recorder
        rec.paused = not rec.paused
        self.pause_rec.configure(text="繼續錄製" if rec.paused else "暫停錄製")
        self.record_status.set("錄製已暫停" if rec.paused else "● 錄製中")

    def stop_record(self):
        rec, self.recorder = self.recorder, None
        if rec:
            self.record_btn.configure(text="開始錄製")
            self.pause_rec.configure(text="暫停錄製", state="disabled")
            try:
                rec.file.close()
                self.record_status.set(f"已儲存 {rec.count} 筆  " + Path(rec.file.name).name[:28])
            except OSError as exc:
                self.record_status.set("存檔失敗")
                messagebox.showerror("存檔失敗", str(exc))

    def switch_source(self, name):
        self.stop_record()
        if self.board is not None:
            self.board.close()
            self.board = None
        self.player = None
        self.pause_play.configure(state="disabled", text="暫停回放")
        self.reset_samples()
        self.source.set(name)
        self.status.set("等待資料")
        self.details.set("")

    def start_demo(self):
        self.switch_source("Demo ｜ 模擬脈搏 72 BPM")
        self.player = Playback(demo_samples(), time.monotonic())

    def open_csv(self):
        path = filedialog.askopenfilename(filetypes=[("CSV", "*.csv")])
        if path:
            try:
                rows = read_csv(path)
            except (OSError, ValueError, csv.Error) as exc:
                messagebox.showerror("無法回放", str(exc))
                return
            self.switch_source("回放 ｜ " + Path(path).name[:40])
            self.player = Playback(rows, time.monotonic())
            self.pause_play.configure(state="normal")

    def toggle_play(self):
        self.player.toggle(time.monotonic())
        self.pause_play.configure(text="繼續回放" if self.player.paused_at is not None else "暫停回放")

    def reset_samples(self):
        self.samples.clear()
        self.bandpass.reset()
        self.finger.reset()
        self.recent_bpms.clear()
        self.bpm.set("—")
        self.fft.set("—")
        self.estimates = (None, None)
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
        self.switch_source("Arduino ｜ 即時心跳監測")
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
                    self.stop_record()
                    self.reset_samples()
                else:
                    self.elapsed += delta_us / 1e6
            self.last_tick = tick
            self.last_data_at = now
            self.add_sample(self.elapsed, adc)

    def add_sample(self, t, adc):
        if self.finger.update(t, adc):
            self.bandpass.reset()
            self.recent_bpms.clear()
        filtered = self.bandpass(adc)
        self.samples.append((t, adc, filtered))
        if self.recorder:
            try:
                self.recorder.write(t, adc, filtered, *self.estimates)
            except OSError as exc:
                self.stop_record()
                self.record_status.set("錄製中斷")
                messagebox.showerror("錄製中斷", str(exc))

    def refresh(self):
        now = time.monotonic()
        if self.player is not None and self.player.pending is not None:
            changed = False
            for t, adc, split in self.player.due(now):
                if split:
                    self.reset_samples()
                self.add_sample(t, adc)
                changed = True
            finished = self.player.pending is None
            if changed and len(self.samples) >= 20 and (finished or now - self.last_render >= .12):
                if finished:
                    self.last_estimate = 0
                self.draw_waveform(now)
            if finished:
                self.pause_play.configure(state="disabled", text="回放結束")
                self.details.set("回放結束 ｜ " + self.details.get())
                self.stop_record()
        elif self.board is not None:
            try:
                self.read_samples(now)
            except (serial.SerialException, OSError):
                self.stop_record()
                self.board.close()
                self.board = None
                self.reset_samples()
                self.status.set("序列埠已中斷")
                self.details.set("請確認 USB 接線後按「連線／重連」。")
            else:
                if now - max(self.connect_started, self.last_data_at) > 3:
                    self.stop_record()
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
        display = timestamps >= latest_t - self.window.get()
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
            spec_t = spec_source = np.array([])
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
            visible_peaks = peak_idx[timestamps[peak_idx] >= latest_t - self.window.get()]
            peak_times = timestamps[visible_peaks] - latest_t
            peak_values = filtered[visible_peaks]
            spec_t, spec_source = timestamps[idx], filtered[idx]

        self.peak_dots.set_data(peak_times, peak_values)

        freq, mag, fft = spectrum(spec_t, spec_source, rate)
        self.spec_line.set_data(freq, mag)
        if len(mag):
            self.ax_spec.set_ylim(0, max(1.0, float(mag.max()) * 1.15))
            if fft is not None:
                best = np.argmin(abs(freq - fft / 60))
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
        peak = smoothed if result is not None else None
        self.fft.set("—" if fft is None else str(round(fft)))
        self.estimates = (peak, None if fft is None else round(fft, 2))
        if peak is not None and fft is not None:
            message = agreement(peak, fft, spec_t[-1] - spec_t[0])
        elif peak is not None:
            message = "FFT 等待連續訊號"
        self.status.set(message)
        self.details.set(
            (self.board.port if self.board else "訊號時間") +
            f" · {latest_t:.1f} s · {rate:.0f} Hz · ADC {round(raw[-1])} / 1023"
            "    ｜    心率分析窗最多 8 秒"
        )

    def close(self):
        self.stop_record()
        if self.board is not None:
            self.board.close()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=None, help="序列埠（省略時自動偵測，預設 COM3）")
    parser.add_argument("--demo", action="store_true", help="直接啟動模擬訊號")
    args = parser.parse_args()
    root = tk.Tk()
    HeartMonitor(root, args.port or ("COM3" if args.demo else find_default_port()), args.demo)
    root.mainloop()


if __name__ == "__main__":
    main()
