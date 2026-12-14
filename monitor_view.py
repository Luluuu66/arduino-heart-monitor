"""Qt display and plots for the pulse monitor."""
import numpy as np

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import (QWidget, QLabel, QPushButton, QButtonGroup,
                             QHBoxLayout, QVBoxLayout, QLineEdit)
import pyqtgraph as pg

from pulse_analysis import BAND_HZ

NIGHT = "#202020"
WHITE = "#f3f0e9"
MUTED = "#b9b8b4"
CORAL = "#f19372"
PINK = "#ff2353"
DARK = "#141414"
MONO = "Consolas"


def button(text, action=None, accent=False):
    btn = QPushButton(text)
    btn.setProperty("accent", accent)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setMinimumHeight(34)
    if action:
        btn.clicked.connect(action)
    return btn


def controls(app):
    panel = QWidget()
    panel.setObjectName("controls")
    panel.setFixedWidth(276)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(17, 8, 17, 8)
    layout.setSpacing(7)
    layout.addStretch()
    readings = QHBoxLayout()
    for name, value in (("PEAK / 波峰", app.bpm), ("FFT / 頻譜", app.fft)):
        column = QVBoxLayout()
        title = QLabel(name)
        title.setStyleSheet(f"color:{MUTED};font:bold 13px Consolas;")
        column.addWidget(title)
        column.addWidget(value)
        readings.addLayout(column)
    layout.addLayout(readings)
    unit = QLabel("BPM  ·  每分鐘脈搏")
    unit.setStyleSheet(f"color:{MUTED};font:12px Consolas;")
    layout.addWidget(unit)
    divider = QWidget()
    divider.setFixedHeight(1)
    divider.setStyleSheet("background:#60605c;")
    layout.addWidget(divider)
    layout.addStretch()

    def heading(title):
        label = QLabel(title)
        label.setStyleSheet(f"color:{MUTED};font:bold 14px Consolas;")
        layout.addWidget(label)

    def row(*widgets):
        line = QHBoxLayout()
        line.setSpacing(4)
        for widget in widgets:
            line.addWidget(widget, 1)
        layout.addLayout(line)

    heading("A  / INPUT   訊號來源")
    app.port_name = QLineEdit()
    app.port_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
    app.port_name.returnPressed.connect(app.connect_board)
    row(app.port_name, button("連線／重連", app.connect_board))
    app.demo_btn = button("▶   Demo   模擬訊號", app.start_demo)
    layout.addWidget(app.demo_btn)
    app.pause_play = button("暫停回放", app.toggle_play)
    row(button("開啟 CSV", app.open_csv), app.pause_play)
    layout.addStretch()
    heading("B  / WINDOW   波形秒數")
    app.windows = QButtonGroup(panel)
    buttons = []
    for seconds in range(5, 31, 5):
        btn = button(str(seconds))
        btn.setCheckable(True)
        btn.setMinimumWidth(0)
        app.windows.addButton(btn, seconds)
        buttons.append(btn)
    app.windows.idClicked.connect(app.change_window)
    row(*buttons)
    layout.addStretch()
    heading("C  / SAVE   資料儲存")
    app.record_btn = button("開始錄製", app.toggle_record, True)
    app.pause_rec = button("暫停錄製", app.toggle_pause)
    app.pause_rec.setEnabled(False)
    row(app.record_btn, app.pause_rec)
    layout.addWidget(button("匯出波形 PNG", app.save_plot))
    app.record_status.setStyleSheet(f"color:{CORAL};font-size:13px;")
    app.record_status.setWordWrap(True)
    app.record_status.setFixedHeight(38)
    layout.addWidget(app.record_status)
    layout.addStretch()
    return panel



PAPER = "#eae9de"
INK = "#24251f"
GRAPHITE = "#595b52"
RUST = "#ae4625"
DIGITS = {
    "0": (14,17,19,21,25,17,14), "1": (4,12,4,4,4,4,14),
    "2": (14,17,1,2,4,8,31), "3": (30,1,1,14,1,1,30),
    "4": (2,6,10,18,31,2,2), "5": (31,16,16,30,1,1,30),
    "6": (14,16,16,30,17,17,14), "7": (31,1,2,4,8,8,8),
    "8": (14,17,17,14,17,17,14), "9": (14,17,17,15,1,1,14),
    "—": (0,0,0,31,0,0,0),
}


class Readout(QLabel):
    """Keep the measurement as accessible text while painting a 5 x 7 matrix."""
    def __init__(self, color):
        super().__init__("—")
        self.ink = QColor(color)
        self.setFixedHeight(50)
        self.setMinimumWidth(106)

    def paintEvent(self, event):
        painter = QPainter(self)
        for index, char in enumerate(self.text()):
            for row, bits in enumerate(DIGITS.get(char, DIGITS["—"])):
                for col in range(5):
                    if bits & (16 >> col):
                        painter.fillRect(36*index + 6*col, 5+6*row, 5, 5, self.ink)
        painter.end()


class PulsePlot(pg.PlotWidget):
    """A low-contrast character fill between the filtered trace and zero."""
    trace = None

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.trace is None:
            return
        x, y = self.trace.getData()
        if x is None or len(x) < 2:
            return
        view = self.getViewBox()
        rect = view.sceneBoundingRect()
        (left, right), (lo, hi) = view.viewRange()
        if not lo < 0 < hi or rect.width() < 10:
            return
        painter = QPainter(self.viewport())
        painter.setClipRect(rect)
        font = QFont(MONO)
        font.setPixelSize(10)
        painter.setFont(font)
        dx, dy = 6, 9
        n = int(rect.width()/dx)
        sample = left + (np.arange(n)+.5) * dx * (right-left) / rect.width()
        edge = (right-left) * dx * .45 / rect.width()
        values = np.interp([sample-edge, sample, sample+edge], x, y, left=0, right=0)
        zero = rect.top() + hi*rect.height()/(hi-lo)
        height = values * rect.height()/(hi-lo)
        for sign in (1, -1):
            inside = (sign * height).min(axis=0)
            for level in range(int(max(inside)/dy)):
                char = ".:+=#"[min(level//3, 4)]
                painter.setPen(QColor("#909187" if level > 3 else "#a7a89c"))
                baseline = round(zero-sign*(level+.5)*dy+3)
                for col in np.flatnonzero(inside > (level+1)*dy+2):
                    painter.drawText(round(rect.left()+int(col)*dx), baseline, char)
        painter.end()


def make_charts(app):
    app.charts = QWidget()
    app.charts.setObjectName("plots")
    stack = QVBoxLayout(app.charts)
    stack.setContentsMargins(20, 16, 20, 15)
    stack.setSpacing(18)

    def plot(title, unit, limits, main=False):
        section = QVBoxLayout()
        section.setSpacing(8)
        captions = QHBoxLayout()
        name = QLabel(title)
        name.setStyleSheet(f"color:{INK};font:bold {16 if main else 14}px Consolas;")
        captions.addWidget(name)
        captions.addStretch()
        units = QLabel(unit)
        units.setStyleSheet(f"font:12px Consolas;color:{GRAPHITE};")
        captions.addWidget(units)
        section.addLayout(captions)
        graph = (PulsePlot if main else pg.PlotWidget)(background=PAPER)
        graph.setMinimumSize(0, 0)
        graph.setMouseEnabled(x=False, y=False)
        graph.setMenuEnabled(False)
        graph.hideButtons()
        graph.showGrid(x=True, y=False, alpha=.11)
        graph.setYRange(*limits, padding=0)
        graph.getAxis("left").setWidth(36)
        for side in ("bottom", "left"):
            axis = graph.getAxis(side)
            axis.setTextPen(GRAPHITE)
            axis.setPen("#afafa2")
            axis.setTickFont(QFont(MONO, 9))
        section.addWidget(graph, 1)
        return graph, section

    app.ax_filt, main = plot("01   脈搏波形 / PPG", "0.5–5 Hz   ·   TIME [s]", (-2, 2), True)
    app.ax_raw, raw = plot("02   原始訊號", "ADC / s", (0, 1023))
    app.ax_spec, spec = plot("03   頻譜", "FFT / Hz", (0, 1))
    stack.addLayout(main, 3)
    rule = QWidget()
    rule.setFixedHeight(1)
    rule.setStyleSheet("background:#a5a598;")
    stack.addWidget(rule)
    pair = QHBoxLayout()
    pair.setSpacing(20)
    pair.addLayout(raw, 1)
    pair.addLayout(spec, 1)
    stack.addLayout(pair, 2)
    app.ax_spec.setXRange(0, BAND_HZ[1], padding=0)
    app.raw_line = app.ax_raw.plot(pen=pg.mkPen(GRAPHITE, width=1.2), antialias=True)
    app.filt_line = app.ax_filt.plot(pen=pg.mkPen(INK, width=1.9), antialias=True)
    app.ax_filt.trace = app.filt_line
    app.spec_line = app.ax_spec.plot(pen=pg.mkPen(RUST, width=1.7), antialias=True)
    marker = dict(pen=None, symbol="s", symbolBrush=PINK, symbolPen=None, symbolSize=7)
    app.peak_dots = app.ax_filt.plot(**marker)
    app.spec_peak = app.ax_spec.plot([], [], **marker)


def build_view(app):
    app.setWindowTitle("PULSE 01  |  即時脈搏監測")
    app.setMinimumSize(800, 640)
    app.resize(1120, 800)
    app.resize(app.size().boundedTo(app.screen().availableGeometry().size() * .93))
    app.setStyleSheet(f"""
        QWidget {{color:{WHITE};font:14px 'Microsoft JhengHei UI';}}
        HeartMonitor, #plots {{background:{PAPER};}}
        #controls {{background:{NIGHT};}}
        #footer {{background:{DARK};}}
        QLineEdit, QPushButton {{background:#272727;border:1px solid #777673;
                              min-height:32px;font-weight:bold;}}
        QPushButton:hover, QLineEdit:focus {{border-color:{CORAL};}}
        QPushButton[accent=true], QPushButton:checked {{
            background:{CORAL};color:{DARK};border-color:{CORAL};}}
        QPushButton:pressed {{background:#fbb39a;color:{DARK};}}
        QPushButton:disabled {{color:#959493;border-color:#484846;background:{NIGHT};}}
    """)
    layout = QVBoxLayout(app)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    app.bpm, app.fft = Readout(WHITE), Readout(CORAL)
    app.record_status = QLabel("未錄製")
    header = QHBoxLayout()
    header.setContentsMargins(22, 14, 18, 14)
    header.setSpacing(14)
    mark = QHBoxLayout()
    mark.setSpacing(3)
    for height in [6, 14, 29, 19, 9, 15, 5]:
        bar = QWidget()
        bar.setFixedSize(4, height)
        bar.setStyleSheet(f"background:{PINK};")
        mark.addWidget(bar)
    header.addLayout(mark)
    title = QLabel("PULSE   /   脈搏監測")
    title.setStyleSheet(f"color:{INK};font:bold 20px Consolas;")
    header.addWidget(title)
    header.addStretch()
    app.source = QLabel()
    app.source.setStyleSheet(f"color:{INK};font:bold 14px Consolas;")
    app.source.setMaximumWidth(410)
    header.addWidget(app.source)
    layout.addLayout(header)
    line = QWidget()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background:{NIGHT};")
    layout.addWidget(line)
    body = QHBoxLayout()
    body.setSpacing(0)
    make_charts(app)
    body.addWidget(app.charts, 1)
    body.addWidget(controls(app))
    layout.addLayout(body, 1)
    footer = QWidget()
    footer.setObjectName("footer")
    bar = QHBoxLayout(footer)
    bar.setContentsMargins(18, 10, 18, 10)
    app.status, app.details = QLabel(), QLabel()
    app.status.setStyleSheet(f"font-weight:bold;color:{CORAL};")
    app.details.setStyleSheet("font-size:13px;")
    bar.addWidget(app.status)
    bar.addStretch()
    bar.addWidget(app.details)
    layout.addWidget(footer)
