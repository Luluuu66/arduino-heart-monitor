"""Pulse filtering and heart rate estimation."""
import numpy as np

NOMINAL_FS = 100.0
HR_SECONDS = 8.0
BAND_HZ = (0.5, 5.0)
MIN_BPM = 35
MAX_BPM = 190
NO_FINGER_HIGH = 1000
NO_FINGER_LOW = 2
NO_FINGER_SECONDS = 0.4
SETTLE_SECONDS = 1.5
MIN_PEAK_WINDOW_SECONDS = 1.5
MIN_SIGNAL_SPREAD = 0.8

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


def spectrum(times, values, fs):
    """Hann amplitude spectrum and independent dominant frequency estimate."""
    empty = np.array([])
    if len(values) < 20:
        return empty, empty, None
    window = np.hanning(len(values))
    n = max(8192, len(values))
    mag = 2 * np.abs(np.fft.rfft((values - values.mean()) * window, n)) / window.sum()
    freq = np.fft.rfftfreq(n, 1 / fs)
    show = freq <= BAND_HZ[1]
    bpm = None
    # Require at least four seconds and reject flat or interrupted signals.
    if (times[-1] - times[0] >= 4 and np.max(np.diff(times)) <= 3 / fs
            and np.ptp(np.percentile(values, [5, 95])) >= MIN_SIGNAL_SPREAD):
        candidates = np.flatnonzero((freq >= MIN_BPM / 60) & (freq <= MAX_BPM / 60)
                                    & (mag > np.roll(mag, 1)) & (mag >= np.roll(mag, -1)))
        if candidates.size:
            k = candidates[np.argmax(mag[candidates])]
            bpm = freq[k] * 60
    return freq[show], mag[show], bpm


def agreement(peak, fft, duration):
    if peak is None or fft is None:
        return ""
    tolerance = 60 / duration
    if abs(peak - fft) <= tolerance:
        return "兩法接近"
    if abs(max(peak, fft) - 2 * min(peak, fft)) <= tolerance:
        return "可能倍頻，請檢查波形"
    return "兩法差異大，請檢查波形"


