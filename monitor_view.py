"""Paper and pixel display for the pulse monitor."""
import random
import tkinter as tk

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from pulse_analysis import BAND_HZ

PAPER = "#e9e7db"
INK = "#191915"
MUTED = "#605f56"
RULE = "#aaa99d"
ORANGE = "#e67c50"
RUST = "#ac4524"
PINK = "#ea2052"
MONO = "Consolas"
CJK = "Microsoft JhengHei UI"


def landscape(canvas, width):
    """Draw once per resize, keeping the numeric readouts on clear paper."""
    canvas.delete("art")
    rng = random.Random(31)
    cols = max(0, (width - 390) // 5)
    for row in range(12):
        line = []
        for col in range(cols):
            x = col / cols
            height = max(0, 10 - abs(x - .32) * 35, 6 - abs(x - .15) * 32,
                         6 - abs(x - .49) * 40, 4 - abs(x - .99) * 36)
            depth = height + row - 11
            if abs(depth) < .45:
                ch = rng.choice("74-=+")
            elif depth > 0 and rng.random() < .25 + .05 * depth:
                ch = rng.choice("=:0--.8+·1")
            else:
                ch = " "
            line.append(ch)
        canvas.create_text(390, 138 - (11-row)*8, text="".join(line), anchor="sw",
                           fill=MUTED, font=(MONO, -9), tags="art")
    for row in range(3):
        road = "".join(rng.choice("───────-:─=─.─0─8─  ") for _ in range(width//5+5))
        canvas.create_text(0, 138+row*7, anchor="nw", text=road, fill=MUTED,
                           font=(MONO, -9), tags="art")
    # A tiny heart on wheels. Four pixels per cell at the native scale.
    sprite = (
        "   oooo   oooo    ",
        "  orrooo oooooo   ",
        "  orooooooooooo   ",
        "  ooooooookoooook ",
        "  doooooookooooo  ",
        "   doooooooooo    ",
        "    dooooookkk    ",
        "     doooooo  k   ",
        "   kk  dooo  kk   ",
        "  k  k bddbbk  k  ",
        " k pp kbbbbk pp k ",
        " k pp k    k pp k ",
        "  k  k      k  k  ",
        "   kk        kk   ",
    )
    colors = dict(o=ORANGE, r="#f8ac79", k=INK, d="#bf542f", b="#64668a", p=PAPER)
    for j, line in enumerate(sprite):
        for i, cell in enumerate(line):
            if cell in colors:
                x, y = int(width*.78) + 4*i, 86 + 4*j
                canvas.create_rectangle(x, y, x+4, y+4, fill=colors[cell], outline="", tags="art")
    canvas.tag_lower("art")


def header(app):
    top = tk.Canvas(app.root, height=160, bg=PAPER, highlightthickness=0)
    top.pack(fill="x")
    top.bind("<Configure>", lambda event: landscape(top, event.width))
    top.create_text(24, 22, text="PULSE  /  01", anchor="w", font=(MONO, -20, "bold"), fill=INK)
    top.create_text(183, 22, text="脈搏監測", anchor="w", font=(CJK, -15, "bold"), fill=INK)
    for x, title, value, color in ((24, "PEAK  波峰", app.bpm, INK),
                                   (209, "FFT  頻譜", app.fft, RUST)):
        top.create_text(x, 56, anchor="w", text=title, font=(MONO, -14, "bold"), fill=MUTED)
        tk.Label(top, textvariable=value, font=(MONO, -60, "bold"), bg=PAPER,
                 fg=color, padx=0, pady=0).place(x=x-2, y=98, anchor="w")
        top.create_text(x+106, 110, anchor="w", text="BPM", font=(MONO, -15, "bold"), fill=color)
    badge = tk.Frame(top, bg=INK, padx=12, pady=7)
    badge.place(relx=1, x=-22, y=14, anchor="ne")
    tk.Label(badge, text="■", fg=ORANGE, bg=INK, font=(MONO, -16)).pack(side="left")
    tk.Label(badge, textvariable=app.source, fg=PAPER, bg=INK, wraplength=310,
             font=(CJK, -14, "bold")).pack(side="left", padx=(8, 0))
    tk.Frame(app.root, bg=PINK, height=3).pack(fill="x")


def button(parent, text, command, bg=PAPER, disabled=False):
    btn = tk.Button(parent, text=text, command=command, bg=bg, fg=PAPER if bg == INK else INK,
                    activebackground=ORANGE if bg != ORANGE else INK,
                    activeforeground=INK if bg != ORANGE else PAPER, disabledforeground="#88877c",
                    font=(CJK, -14, "bold"), cursor="hand2", relief="flat", bd=0,
                    highlightthickness=0, pady=5, state="disabled" if disabled else "normal")
    return btn


def controls(app, panel):
    def section(title):
        tk.Label(panel, text=title, anchor="w", fg=MUTED, bg=PAPER,
                 font=(MONO, -14, "bold")).pack(fill="x", pady=(10, 4))

    def row():
        line = tk.Frame(panel, bg=INK, padx=1, pady=1)
        line.pack(fill="x", pady=3)
        line.columnconfigure((0, 1), weight=1, uniform="pair")
        return line

    section("01 / INPUT   訊號來源")
    line = row()
    port = tk.Entry(line, textvariable=app.port_name, bg=PAPER, fg=INK,
                    font=(MONO, -16), justify="center", relief="flat", width=7)
    port.grid(row=0, column=0, sticky="nsew")
    port.bind("<Return>", lambda _: app.connect())
    button(line, "連線／重連", app.connect, INK).grid(row=0, column=1, sticky="ew")
    app.demo_btn = button(row(), "▶   Demo   模擬訊號", app.start_demo, ORANGE)
    app.demo_btn.pack(fill="x")
    line = row()
    button(line, "開啟 CSV", app.open_csv).grid(row=0, column=0, sticky="ew")
    app.pause_play = button(line, "暫停回放", app.toggle_play, disabled=True)
    app.pause_play.grid(row=0, column=1, sticky="ew", padx=(1, 0))

    section("02 / WINDOW   波形秒數")
    line = row()
    line.columnconfigure(tuple(range(6)), weight=1, uniform="seconds")
    for i, seconds in enumerate(range(5, 31, 5)):
        tk.Radiobutton(line, text=str(seconds), variable=app.window, value=seconds,
                       command=app.change_window, indicatoron=False, font=(MONO, -15, "bold"),
                       bg=PAPER, fg=INK, selectcolor=ORANGE, activebackground=ORANGE,
                       relief="flat", offrelief="flat", bd=0, highlightthickness=0,
                       cursor="hand2", pady=5).grid(row=0, column=i, sticky="ew", padx=(int(i>0), 0))

    section("03 / SAVE   資料儲存")
    line = row()
    app.record_btn = button(line, "開始錄製", app.toggle_record, INK)
    app.record_btn.grid(row=0, column=0, sticky="ew")
    app.pause_rec = button(line, "暫停錄製", app.toggle_pause, disabled=True)
    app.pause_rec.grid(row=0, column=1, sticky="ew", padx=(1, 0))
    button(row(), "匯出波形 PNG", app.save_plot).pack(fill="x")
    tk.Label(panel, textvariable=app.record_status, font=(CJK, -13), bg=PAPER,
             fg=RUST, anchor="w", justify="left", wraplength=224).pack(fill="x", pady=5)


def build_view(app):
    root = app.root
    root.title("PULSE 01  |  即時脈搏監測")
    root.configure(bg=PAPER)
    root.geometry(f"{min(1120, root.winfo_screenwidth()-40)}x{min(800, root.winfo_screenheight()-90)}")
    root.minsize(800, 640)
    header(app)
    footer = tk.Frame(root, bg=INK, padx=16, pady=8)
    footer.pack(side="bottom", fill="x")
    tk.Label(footer, textvariable=app.status, bg=INK, fg="#ff996b",
             font=(CJK, -14, "bold")).pack(side="left")
    tk.Label(footer, textvariable=app.details, bg=INK, fg=PAPER,
             font=(CJK, -13), anchor="e").pack(side="right", fill="x", expand=True)

    panel = tk.Frame(root, bg=PAPER, width=270)
    panel.pack(side="right", fill="y")
    panel.pack_propagate(False)
    tk.Frame(root, width=1, bg=RULE).pack(side="right", fill="y", pady=14)
    inner = tk.Frame(panel, bg=PAPER)
    inner.pack(fill="x", padx=18, expand=True)
    controls(app, inner)

    fig = Figure(figsize=(7, 5), facecolor=PAPER)
    fig.subplots_adjust(left=.105, right=.96, top=.925, bottom=.075, hspace=.76)
    app.ax_raw = fig.add_subplot(311)
    app.ax_filt = fig.add_subplot(312, sharex=app.ax_raw)
    app.ax_spec = fig.add_subplot(313)
    for ax, title, unit in ((app.ax_raw, "01   RAW / ADC", "TIME  [s]"),
                            (app.ax_filt, "02   FILTERED / PPG", "TIME  [s]"),
                            (app.ax_spec, "03   SPECTRUM / FFT", "FREQ  [Hz]")):
        ax.set_facecolor(PAPER)
        ax.grid(color=RULE, linestyle=(0, (2, 4)), linewidth=.65)
        ax.set_axisbelow(True)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=4, prune="both"))
        for side, spine in ax.spines.items():
            spine.set_visible(side == "bottom")
            spine.set_color(MUTED)
        ax.tick_params(colors=MUTED, labelsize=8, length=0, pad=5)
        for label in ax.get_xticklabels() + ax.get_yticklabels():
            label.set_fontfamily("DejaVu Sans Mono")
        ax.set_title(title, loc="left", fontfamily="DejaVu Sans Mono", fontsize=10,
                     fontweight="bold", color=INK)
        ax.set_title(unit, loc="right", fontfamily="DejaVu Sans Mono", fontsize=8, color=MUTED)
    app.ax_raw.set(xlim=(-app.window.get(), 0), ylim=(0, 1023))
    app.ax_filt.set_ylim(-2, 2)
    app.ax_spec.set(xlim=(0, BAND_HZ[1]), ylim=(0, 1))
    app.raw_line, = app.ax_raw.plot([], [], color=MUTED, lw=1.1)
    app.filt_line, = app.ax_filt.plot([], [], color=INK, lw=1.6)
    app.spec_line, = app.ax_spec.plot([], [], color=RUST, lw=1.5)
    app.peak_dots, = app.ax_filt.plot([], [], "s", color=PINK, markersize=5, clip_on=False)
    app.spec_peak, = app.ax_spec.plot([], [], "s", color=PINK, markersize=5, clip_on=False)
    app.canvas = FigureCanvasTkAgg(fig, master=root)
    app.canvas.get_tk_widget().pack(fill="both", expand=True, padx=6)
