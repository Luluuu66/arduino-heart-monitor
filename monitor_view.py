"""Pulse monitor interface, built with Qt 6 and PyQtGraph."""
from math import sin, pi

from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QColor, QFont, QPainter, QLinearGradient, QPainterPath, QPicture
from PyQt6.QtWidgets import (QWidget, QLabel, QPushButton, QButtonGroup, QHBoxLayout,
                             QVBoxLayout, QLineEdit, QSizePolicy)
import pyqtgraph as pg

from pulse_analysis import BAND_HZ

GROUND = "#f3f8fb"
INK = "#16364b"
SOFT = "#526e80"
TEAL = "#007e80"
IRIS = "#6650bc"
MONO = "Consolas"


class FileLabel(QLabel):
    def setText(self, text):
        self.full_text = text
        self.setToolTip(text)
        super().setText(self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(getattr(self, "full_text", self.text()))


def label(text, size=14, color=INK, bold=False, mono=False, elide=False):
    item = FileLabel(text) if elide else QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    face = MONO if mono else "Microsoft JhengHei UI"
    item.setStyleSheet(f"color:{color};font:{'bold' if bold else 'normal'} {size}px '{face}';")
    return item


def button(text, action=None, role="quiet"):
    btn = QPushButton(text)
    btn.setProperty("role", role)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if action:
        btn.clicked.connect(action)
    return btn


class Ribbon(QWidget):
    """Decorative type texture, separate from the measured data."""
    def __init__(self, app):
        super().__init__()
        self.setMinimumHeight(148)
        self.setMaximumHeight(186)
        row = QHBoxLayout(self)
        row.setContentsMargins(30, 12, 20, 12)
        row.setSpacing(25)
        for title, value, color in (("波峰法   /   PEAK", app.bpm, TEAL),
                                     ("頻譜法   /   FFT", app.fft, IRIS)):
            metric = QVBoxLayout()
            metric.setSpacing(0)
            metric.addStretch()
            metric.addWidget(label(title, 14, color, True))
            numbers = QHBoxLayout()
            numbers.setSpacing(6)
            numbers.addWidget(value)
            unit = label("BPM", 15, color, True, True)
            unit.setContentsMargins(0, 0, 0, 19)
            numbers.addWidget(unit, 0, Qt.AlignmentFlag.AlignBottom)
            numbers.addStretch()
            numbers.addStrut(82)
            metric.addSpacing(2)
            metric.addLayout(numbers)
            metric.addStretch()
            cell = QWidget()
            cell.setLayout(metric)
            cell.setFixedWidth(177)
            row.addWidget(cell)
        row.addStretch(1)

    def resizeEvent(self, event):
        self.art = None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if getattr(self, "art", None) is None:
            self.art = self.draw_ribbon()
        painter.drawPicture(0, 0, self.art)
        painter.end()

    def draw_ribbon(self):
        picture = QPicture()
        p = QPainter(picture)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        mask = QPainterPath()
        mask.addRoundedRect(QRectF(self.rect()), 28, 28)
        wash = QLinearGradient(0, 0, w, h)
        wash.setColorAt(0, QColor("#d2f4ed"))
        wash.setColorAt(.48, QColor("#e0f2f9"))
        wash.setColorAt(1, QColor("#e4defc"))
        p.fillPath(mask, wash)
        p.setClipPath(mask)
        font = QFont(MONO)
        font.setPixelSize(10)
        p.setFont(font)
        start = 420
        for j in range(19):
            v = j / 18
            for x in range(start, w, 7):
                u = (x-start) / max(1, w-start)
                y = h * (.5 + .25*sin(2*pi*(u*1.22 + v*.37)) +
                         .11*sin(2*pi*(u*2.15 - v*.25)) + (v-.5)*.21)
                color = QColor(TEAL if j < 9 else IRIS)
                color.setAlphaF(min(1, u*4) * (.36 + .52*abs(2*v-1)))
                p.setPen(color)
                glyph = ".:·+*"[int((.5+.49*sin(12*u + 3*v))*5)]
                p.drawText(x, round(y), glyph)
        p.end()
        return picture


def header(app):
    row = QHBoxLayout()
    row.setSpacing(8)
    logo = QHBoxLayout()
    logo.setSpacing(3)
    for i, height in enumerate((9, 19, 32, 22, 12)):
        stroke = QWidget()
        stroke.setFixedSize(5, height)
        stroke.setStyleSheet(f"background:{TEAL if i < 3 else IRIS};border-radius:2px;")
        logo.addWidget(stroke)
    row.addLayout(logo)
    row.addSpacing(4)
    row.addWidget(label("Pulse", 25, INK, True))
    row.addWidget(label("脈搏監測", 14, SOFT))
    row.addStretch()
    app.port_name = QLineEdit()
    app.port_name.setFixedWidth(82)
    app.port_name.setToolTip("Arduino 序列埠")
    app.port_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
    app.port_name.returnPressed.connect(app.connect_board)
    row.addWidget(app.port_name)
    row.addWidget(button("連線", app.connect_board, "soft"))
    app.demo_btn = button("模擬", app.start_demo)
    row.addWidget(app.demo_btn)
    row.addWidget(button("開啟 CSV", app.open_csv))
    app.pause_play = button("暫停回放", app.toggle_play)
    row.addWidget(app.pause_play)
    return row


def window_selector(app):
    row = QHBoxLayout()
    row.setSpacing(4)
    app.source = label("", 14, SOFT, True, elide=True)
    app.source.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    row.addWidget(app.source, 1)
    row.addWidget(label("顯示秒數", 13, SOFT))
    row.addSpacing(6)
    app.windows = QButtonGroup(app)
    for seconds in range(5, 31, 5):
        btn = button(str(seconds), role="time")
        btn.setCheckable(True)
        btn.setFixedSize(34, 32)
        app.windows.addButton(btn, seconds)
        row.addWidget(btn)
    app.windows.idClicked.connect(app.change_window)
    return row


def make_charts(app):
    app.charts = QWidget()
    app.charts.setObjectName("plots")
    stack = QHBoxLayout(app.charts)
    stack.setContentsMargins(0, 4, 0, 4)
    stack.setSpacing(28)

    def plot(title, unit, limits):
        section = QVBoxLayout()
        section.setSpacing(7)
        captions = QHBoxLayout()
        captions.addWidget(label(title, 15, INK, True))
        captions.addStretch()
        captions.addWidget(label(unit, 13, SOFT, mono=True))
        section.addLayout(captions)
        graph = pg.PlotWidget(background=GROUND)
        graph.setMinimumSize(0, 0)
        graph.setMouseEnabled(x=False, y=False)
        graph.setMenuEnabled(False)
        graph.hideButtons()
        graph.setYRange(*limits, padding=0)
        graph.getAxis("left").setWidth(36)
        for side in ("bottom", "left"):
            axis = graph.getAxis(side)
            axis.setTextPen(SOFT)
            axis.setPen(None if side == "left" else "#c8d9e1")
            axis.setTickFont(QFont(MONO, 9))
            axis.setStyle(tickLength=0)
        section.addWidget(graph, 1)
        return graph, section

    band = f"帶通濾波 {BAND_HZ[0]:g}–{BAND_HZ[1]:g} Hz"
    app.ax_filt, main = plot("濾波後脈搏波形", band, (-2, 2))
    app.ax_raw, raw = plot("原始訊號", "ADC", (0, 1023))
    app.ax_spec, spec = plot("頻譜分析", "FFT", (0, 1))
    stack.addLayout(main, 2)
    pair = QVBoxLayout()
    pair.setSpacing(17)
    pair.addLayout(raw, 1)
    pair.addLayout(spec, 1)
    stack.addLayout(pair, 1)
    app.ax_spec.setXRange(0, BAND_HZ[1], padding=0)
    app.raw_line = app.ax_raw.plot(pen=pg.mkPen(SOFT, width=1.25), antialias=True)
    app.filt_line = app.ax_filt.plot(pen=pg.mkPen(TEAL, width=2), antialias=True,
                                     fillLevel=0, brush=pg.mkBrush(22,178,158,28))
    app.spec_line = app.ax_spec.plot(pen=pg.mkPen(IRIS, width=1.7), antialias=True,
                                     fillLevel=0, brush=pg.mkBrush(111,80,195,35))
    marker = dict(pen=None, symbol="o", symbolBrush=IRIS,
                  symbolPen=pg.mkPen(GROUND, width=1.5), symbolSize=9)
    app.peak_dots = app.ax_filt.plot(**marker)
    app.spec_peak = app.ax_spec.plot(**marker)


def footer(app):
    row = QHBoxLayout()
    row.setSpacing(8)
    app.record_btn = button("開始錄製", app.toggle_record, "primary")
    app.pause_rec = button("暫停錄製", app.toggle_pause)
    app.pause_rec.setEnabled(False)
    row.addWidget(app.record_btn)
    row.addWidget(app.pause_rec)
    app.record_status = label("未錄製", 13, SOFT, elide=True)
    app.record_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    row.addWidget(app.record_status, 1)
    row.addWidget(button("匯出波形 PNG", app.save_plot, "soft"))
    return row


def build_view(app):
    app.setWindowTitle("Pulse  |  即時脈搏監測")
    app.setMinimumSize(800, 640)
    app.resize(1120, 800)
    app.resize(app.size().boundedTo(app.screen().availableGeometry().size() * .93))
    app.setStyleSheet(f"""
        HeartMonitor, #plots {{background:{GROUND};}}
        QLineEdit, QPushButton {{font:bold 14px 'Microsoft JhengHei UI';color:{INK};
          background:transparent;border:1px solid transparent;border-radius:17px;
          padding:0 13px; min-height:34px;}}
        QLineEdit {{border-color:#c6dbe4; padding:0; font:bold 15px Consolas;}}
        QPushButton[role=soft] {{background:#deebf2;}}
        QPushButton[role=time] {{padding:0;min-height:30px;border-radius:15px;font:bold 14px Consolas;}}
        QPushButton:hover {{background:#d2e8ed;}}
        QPushButton[role=primary], QPushButton:checked {{background:{TEAL};color:white;}}
        QPushButton[role=primary]:hover, QPushButton:pressed {{background:#075c69;color:white;}}
        QLineEdit:focus, QPushButton:focus {{border-color:{IRIS};}}
        QPushButton:disabled {{color:#869daa;}}
    """)
    layout = QVBoxLayout(app)
    layout.setContentsMargins(26, 14, 26, 16)
    layout.setSpacing(12)
    layout.addLayout(header(app))
    app.bpm = label("—", 68, TEAL, True, True)
    app.fft = label("—", 68, IRIS, True, True)
    layout.addWidget(Ribbon(app), 2)
    layout.addLayout(window_selector(app))
    make_charts(app)
    layout.addWidget(app.charts, 5)
    status = QHBoxLayout()
    app.status = label("", 14, TEAL, True)
    app.details = label("", 13, SOFT)
    app.details.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    app.details.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    status.addWidget(app.status)
    status.addWidget(app.details, 1)
    layout.addLayout(status)
    layout.addLayout(footer(app))
