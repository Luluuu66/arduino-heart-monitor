"""Qt display and plots for the pulse monitor."""
import random
import math

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPixmap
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


def landscape(painter, width):
    rng = random.Random(72)
    center = int(width * .60)
    for _ in range(width // 4):
        painter.fillRect(rng.randrange(width), rng.randrange(155), 1, 1, QColor("#797877"))
    font = QFont(MONO)
    font.setPixelSize(9)
    painter.setFont(font)
    step = painter.fontMetrics().horizontalAdvance("0")
    # A ring of alternating slashes above the skyline.
    for y in range(4, 160, 7):
        row = []
        for x in range(0, width, step):
            radius = math.hypot((x-center)*.72, y-176)
            if x < 378:
                ch = " "
            elif 136 < radius < 180:
                ch = "/" if len(row) % 2 else "\\"
            elif 182 < radius < 214 and (x//step + y//7) % 4 == 0:
                ch = "/"
            else:
                ch = " "
            row.append(ch)
        painter.setPen(QColor("#92918e"))
        painter.drawText(0, y, "".join(row))
    for y in range(78, 169, 7):
        row = []
        for x in range(0, width, step):
            peak = 37 + 13*math.sin(x*.032) + 7*math.sin(x*.071) + rng.uniform(-5, 5)
            if x < 375:
                peak = 17 + 5*math.sin(x*.06)
            depth = y - 168 + peak
            if depth < 0:
                ch = " "
            elif depth < 8:
                ch = rng.choice("x/=o^X:·")
            else:
                ch = rng.choice("/\\:..'|   " + " " * int(depth/6))
            row.append(ch)
        painter.setPen(QColor("#b5b4af" if y < 140 else "#828280"))
        painter.drawText(0, y, "".join(row))

    airplane = (
        "                 bbbbbbb        ",
        "               bbwwbbwwbb       ",
        "               bbgwbbgwbb       ",
        "             bbbboooooob        ",
        " w            boooookoo         ",
        " ww          booooooooo    w  o ",
        " wow         dddddddddwwwwww  o ",
        " wwww   wwwwwwwwwwwwwwwwkwkwwwd ",
        " ooooooooooooooooooooooooooo  d ",
        "  dddddddddddddwwwwwwwwwwwww  o ",
        "          oo  wwwwwwww        o ",
        "        oo  wwwwwww             ",
        "       o   wwwww                ",
    )
    palette = dict(w=WHITE, o=CORAL, b="#996b41", d="#c25e45", k=DARK, g="#adaba4")
    for j, row in enumerate(airplane):
        for i, cell in enumerate(row):
            if cell in palette:
                painter.fillRect(center-64+4*i, 57+4*j, 4, 4, QColor(palette[cell]))


class Sky(QWidget):
    def __init__(self, app):
        super().__init__()
        self.setFixedHeight(170)
        self.sky = QPixmap()
        label = QLabel("PULSE  /  01    脈搏監測", self)
        label.setStyleSheet("font: bold 18px Consolas;")
        label.setGeometry(24, 6, 310, 32)
        for x, name, value, color in [(24, "PEAK  波峰", app.bpm, WHITE),
                                      (202, "FFT  頻譜", app.fft, CORAL)]:
            title = QLabel(name, self)
            title.setGeometry(x, 46, 140, 20)
            title.setStyleSheet(f"color:{MUTED}; font:bold 14px Consolas;")
            value.setParent(self)
            value.setGeometry(x-2, 58, 108, 76)
            value.setStyleSheet(f"color:{color}; font:bold 60px Consolas;")
            unit = QLabel("BPM", self)
            unit.setGeometry(x+106, 98, 47, 24)
            unit.setStyleSheet(f"color:{color}; font:bold 15px Consolas;")
        self.source = app.source
        self.source.setParent(self)
        self.source.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.source.setStyleSheet(f"background:{DARK};padding:8px;color:{WHITE};")

    def resizeEvent(self, event):
        self.sky = QPixmap(self.size())
        self.sky.fill(QColor(NIGHT))
        painter = QPainter(self.sky)
        landscape(painter, self.width())
        painter.fillRect(0, 167, self.width(), 3, QColor(PINK))
        painter.end()
        self.source.setGeometry(self.width()-260, 13, 240, 36)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.sky)
        painter.end()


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
    panel.setFixedWidth(268)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(17, 8, 17, 8)
    layout.setSpacing(7)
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

    heading("01 / INPUT   訊號來源")
    app.port_name = QLineEdit()
    app.port_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
    app.port_name.returnPressed.connect(app.connect_board)
    row(app.port_name, button("連線／重連", app.connect_board))
    app.demo_btn = button("▶   Demo   模擬訊號", app.start_demo, True)
    layout.addWidget(app.demo_btn)
    app.pause_play = button("暫停回放", app.toggle_play)
    row(button("開啟 CSV", app.open_csv), app.pause_play)
    layout.addSpacing(10)
    heading("02 / WINDOW   波形秒數")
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
    layout.addSpacing(10)
    heading("03 / SAVE   資料儲存")
    app.record_btn = button("開始錄製", app.toggle_record)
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


def make_charts(app):
    app.charts = QWidget()
    app.charts.setObjectName("plots")
    stack = QVBoxLayout(app.charts)
    stack.setContentsMargins(18, 12, 15, 10)
    stack.setSpacing(5)

    def plot(title, unit, limits):
        captions = QHBoxLayout()
        name = QLabel(title)
        name.setStyleSheet("font:bold 14px Consolas")
        captions.addWidget(name)
        captions.addStretch()
        units = QLabel(unit)
        units.setStyleSheet(f"font:13px Consolas;color:{MUTED}")
        captions.addWidget(units)
        stack.addLayout(captions)
        graph = pg.PlotWidget(background=NIGHT)
        graph.setMinimumSize(0, 0)
        graph.setMouseEnabled(x=False, y=False)
        graph.setMenuEnabled(False)
        graph.hideButtons()
        graph.showGrid(x=True, y=True, alpha=.18)
        graph.setYRange(*limits, padding=0)
        graph.getAxis("left").setWidth(42)
        for side in ("bottom", "left"):
            axis = graph.getAxis(side)
            axis.setTextPen(MUTED)
            axis.setPen("#767673")
            axis.setTickFont(QFont(MONO, 9))
        stack.addWidget(graph, 1)
        return graph

    app.ax_raw = plot("01   RAW / ADC", "TIME  [s]", (0, 1023))
    app.ax_filt = plot("02   FILTERED / PPG", "TIME  [s]", (-2, 2))
    app.ax_spec = plot("03   SPECTRUM / FFT", "FREQ  [Hz]", (0, 1))
    app.ax_spec.setXRange(0, BAND_HZ[1], padding=0)
    app.raw_line = app.ax_raw.plot(pen=pg.mkPen("#c6c5bd", width=1.25), antialias=True)
    app.filt_line = app.ax_filt.plot(pen=pg.mkPen(WHITE, width=1.8), antialias=True)
    app.spec_line = app.ax_spec.plot(pen=pg.mkPen(CORAL, width=1.8), antialias=True)
    marker = dict(pen=None, symbol="s", symbolBrush=PINK, symbolPen=None, symbolSize=7)
    app.peak_dots = app.ax_filt.plot(**marker)
    app.spec_peak = app.ax_spec.plot(**marker)


def build_view(app):
    app.setWindowTitle("PULSE 01  |  即時脈搏監測")
    app.setMinimumSize(800, 640)
    app.resize(1120, 800)
    app.resize(app.size().boundedTo(app.screen().availableGeometry().size() * .93))
    app.setStyleSheet(f"""
        QWidget {{color:{WHITE};font:14px 'Microsoft JhengHei UI';}}
        HeartMonitor, #plots {{background:{NIGHT};}}
        #controls {{border-left:1px solid #494947;}}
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
    app.bpm, app.fft, app.source = QLabel("—"), QLabel("—"), QLabel()
    app.record_status = QLabel("未錄製")
    layout.addWidget(Sky(app))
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
