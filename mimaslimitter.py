"""
MimasLimitter - Windows için uygulama bazlı bant genişliği sınırlayıcı ve engelleyici.
"""

import collections
import ctypes
import math
import os
import re
import socket
import subprocess
import sys
import threading
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, simpledialog, ttk

APP_NAME = "MimasLimitter"


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def relaunch_as_admin():
    args = sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv
    params = " ".join(f'"{a}"' for a in args)
    return ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1) > 32


def fatal(msg):
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror(APP_NAME, msg)
    root.destroy()
    sys.exit(1)


try:
    from PIL import Image, ImageDraw, ImageTk
    from mimas_art import draw_mimas
    from mimas_core import (APP_VERSION, CONFIG_DIR, UNKNOWN, ConnTable, Engine, Stats, dark_titlebar, exe_icon,
                            file_description, fmt_limit, fmt_rate, fmt_size, kill_tcp, load_config, new_rule,
                            rule_empty, save_config)
except ImportError as _e:
    fatal(f"Gerekli modül bulunamadı: {_e.name}\n\nKurmak için:\n\n    python -m pip install -r requirements.txt")

HIST = 600
KB, MB = 1024, 1024 * 1024
STOPS = [64 * KB, 128 * KB, 256 * KB, 512 * KB, MB, 2 * MB, 3 * MB, 5 * MB, 10 * MB, 20 * MB, 50 * MB, 100 * MB]

# ---------------------------------------------------------------------------
# Temalar
# ---------------------------------------------------------------------------
THEMES = {
    "gece": {
        "name": "Mimas Gecesi", "desc": "Derin lacivert, buz mavisi vurgular", "dark": True,
        "side": "#0b0e13", "bg": "#0f1218", "surface": "#151a21", "surface2": "#1b212a", "hover": "#192029",
        "line": "#242c37", "text": "#e8edf3", "muted": "#8a95a5", "faint": "#4f5a6a",
        "accent": "#6cc7d9", "on_accent": "#071418", "down": "#6cc7d9", "up": "#e9a867",
        "limit": "#a99bff", "block": "#ef6f7c", "ok": "#5fd3a0",
    },
    "grafit": {
        "name": "Grafit", "desc": "Nötr gri, sade ve odaklı", "dark": True,
        "side": "#121212", "bg": "#171717", "surface": "#1e1e1e", "surface2": "#262626", "hover": "#232323",
        "line": "#2f2f2f", "text": "#ededed", "muted": "#9b9b9b", "faint": "#5c5c5c",
        "accent": "#5b9cff", "on_accent": "#ffffff", "down": "#5b9cff", "up": "#e5b567",
        "limit": "#c39bff", "block": "#ff6b6b", "ok": "#4fd18b",
    },
    "nebula": {
        "name": "Nebula", "desc": "Mor bulutsu, pembe ve camgöbeği", "dark": True,
        "side": "#0d0b19", "bg": "#120f22", "surface": "#19152e", "surface2": "#211c3b", "hover": "#1d1834",
        "line": "#2c264c", "text": "#ece9ff", "muted": "#9d95c6", "faint": "#5c5487",
        "accent": "#b591ff", "on_accent": "#160b2e", "down": "#7cc8ff", "up": "#ff92c8",
        "limit": "#b591ff", "block": "#ff6b8b", "ok": "#6ee7b7",
    },
    "kutup": {
        "name": "Kutup", "desc": "Ferah açık tema, serin mavi", "dark": False,
        "side": "#edf1f6", "bg": "#f5f7fa", "surface": "#ffffff", "surface2": "#f0f3f7", "hover": "#f6f8fb",
        "line": "#e1e6ed", "text": "#18212c", "muted": "#647184", "faint": "#a8b2c0",
        "accent": "#2d7be0", "on_accent": "#ffffff", "down": "#2b86d6", "up": "#d9822b",
        "limit": "#7559f0", "block": "#e04449", "ok": "#1e9a60",
    },
    "kum": {
        "name": "Kum Tepesi", "desc": "Sıcak krem, toprak tonları", "dark": False,
        "side": "#eee7dc", "bg": "#f5efe6", "surface": "#fffcf7", "surface2": "#f2ebe0", "hover": "#f8f2e9",
        "line": "#e5dacb", "text": "#2a241e", "muted": "#7b6f61", "faint": "#b6a993",
        "accent": "#b4623a", "on_accent": "#ffffff", "down": "#2e7d84", "up": "#c47530",
        "limit": "#7a5bb5", "block": "#c5443b", "ok": "#3d8c57",
    },
}
C = dict(THEMES["gece"])


def mix(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{int(a[i] + (b[i] - a[i]) * t):02x}" for i in range(3))


def round_rect(cv, x0, y0, x1, y1, r, **kw):
    r = max(0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
           x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return cv.create_polygon(pts, smooth=True, **kw)


def fit(text, font, maxw):
    if font.measure(text) <= maxw:
        return text
    while text and font.measure(text + "…") > maxw:
        text = text[:-1]
    return text + "…"


def fit_middle(text, font, maxw):
    if font.measure(text) <= maxw:
        return text
    head, tail = text[: len(text) // 2], text[len(text) // 2:]
    while (head or tail) and font.measure(head + "…" + tail) > maxw:
        if len(head) >= len(tail):
            head = head[:-1]
        else:
            tail = tail[1:]
    return head + "…" + tail


def parse_human(text):
    """'750k', '5m', '2,5 MB/s', '10' (MB) gibi girdileri bayt/sn'ye çevirir."""
    t = text.strip().lower().replace(",", ".").replace("/s", "").replace(" ", "")
    if not t or t in ("0", "sınırsız", "sinirsiz"):
        return 0
    m = re.fullmatch(r"([0-9]*\.?[0-9]+)(k|kb|m|mb|g|gb)?", t)
    if not m:
        raise ValueError(text)
    mult = {"k": KB, "kb": KB, "m": MB, "mb": MB, "g": 1 << 30, "gb": 1 << 30}[m.group(2) or "mb"]
    return int(float(m.group(1)) * mult)


class Fonts:
    def __init__(self, root):
        fams = set(tkfont.families(root))

        def pick(*names, default="TkDefaultFont"):
            return next((n for n in names if n in fams), default)

        ui = pick("Segoe UI Variable Text", "Segoe UI")
        disp = pick("Segoe UI Variable Display", "Segoe UI Semibold", "Segoe UI")
        mono = pick("Cascadia Mono", "Consolas", default="TkFixedFont")
        self.icon_family = pick("Segoe Fluent Icons", "Segoe MDL2 Assets", default="")
        F = lambda fam, size, w="normal": tkfont.Font(root, family=fam, size=size, weight=w)
        self.body, self.bodyb = F(ui, 10), F(ui, 10, "bold")
        self.small, self.smallb = F(ui, 9), F(ui, 9, "bold")
        self.tiny, self.caps = F(ui, 8), F(ui, 8, "bold")
        self.title, self.h2 = F(disp, 15, "bold"), F(disp, 12, "bold")
        self.big = F(disp, 21, "bold")
        self.mono = F(mono, 8)
        self.icon = F(self.icon_family or ui, 14)
        self.icon_s = F(self.icon_family or ui, 10)


GLYPH = {"activity": "", "rules": "", "settings": "", "about": "", "search": "",
         "add": "", "folder": "", "cut": "", "globe": "", "home": "",
         "reset": "", "check": "", "edit": ""}
GLYPH_FALLBACK = {"activity": "≋", "rules": "◈", "settings": "⚙", "about": "ⓘ", "search": "⌕", "add": "+",
                  "folder": "▤", "cut": "✕", "globe": "◍", "home": "⌂", "reset": "↺", "check": "✓", "edit": "✎"}


# ---------------------------------------------------------------------------
# Bileşenler
# ---------------------------------------------------------------------------
def card(parent, **kw):
    return tk.Frame(parent, bg=C["surface"], highlightthickness=1, highlightbackground=C["line"],
                    highlightcolor=C["line"], **kw)


def divider(parent, s, pady=14):
    tk.Frame(parent, bg=C["line"], height=1).pack(fill="x", pady=int(pady * s))


class Switch(tk.Canvas):
    def __init__(self, master, s, value=False, command=None, color=None, bg=None):
        self.w, self.h = int(36 * s), int(20 * s)
        super().__init__(master, width=self.w, height=self.h, bg=bg or C["surface"], highlightthickness=0,
                         bd=0, cursor="hand2")
        self.value, self.command, self.color = bool(value), command, color or C["accent"]
        self.bind("<Button-1>", self._toggle)
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.w, self.h
        round_rect(self, 1, 1, w - 1, h - 1, h / 2, fill=self.color if self.value else C["line"], outline="")
        p = 3
        x = w - h + p if self.value else p
        self.create_oval(x, p, x + h - 2 * p, h - p, fill="#ffffff" if self.value else C["faint"], outline="")

    def set(self, v):
        self.value = bool(v)
        self._draw()

    def _toggle(self, _e=None):
        self.set(not self.value)
        if self.command:
            self.command(self.value)


class Segmented(tk.Frame):
    def __init__(self, master, app, options, value, command=None, bg=None):
        super().__init__(master, bg=C["surface2"], padx=3, pady=3, highlightthickness=1,
                         highlightbackground=C["line"])
        self.command, self.value, self.labels = command, value, {}
        for key, text in options:
            lb = tk.Label(self, text=text, font=app.F.small, bg=C["surface2"], fg=C["muted"], cursor="hand2",
                          padx=int(10 * app.s), pady=int(2 * app.s))
            lb.pack(side="left")
            lb.bind("<Button-1>", lambda _e, k=key: self._click(k))
            self.labels[key] = lb
        self.set(value)

    def _click(self, key):
        self.set(key)
        if self.command:
            self.command(key)

    def set(self, key):
        self.value = key
        for k, lb in self.labels.items():
            on = k == key
            lb.configure(bg=C["surface"] if on else C["surface2"], fg=C["text"] if on else C["muted"])


class Button(tk.Frame):
    def __init__(self, master, app, text, command, icon=None, kind="ghost"):
        s = app.s
        if kind == "primary":
            base, fg, border = C["accent"], C["on_accent"], C["accent"]
        elif kind == "danger":
            base, fg, border = C["surface"], C["block"], C["line"]
        else:
            base, fg, border = C["surface"], C["text"], C["line"]
        super().__init__(master, bg=base, cursor="hand2", highlightthickness=1, highlightbackground=border)
        self.base = base
        self.hover = mix(base, C["text"], 0.10) if kind == "primary" else C["hover"]
        self.parts = [self]
        if icon:
            g = tk.Label(self, text=app.glyph(icon), font=app.F.icon_s, bg=base, fg=fg)
            g.pack(side="left", padx=(int(10 * s), 0), pady=int(5 * s))
            self.parts.append(g)
        t = tk.Label(self, text=text, font=app.F.smallb if kind == "primary" else app.F.small, bg=base, fg=fg)
        t.pack(side="left", padx=(int(6 * s) if icon else int(12 * s), int(12 * s)), pady=int(5 * s))
        self.parts.append(t)
        for p in self.parts:
            p.bind("<Button-1>", lambda _e: command())
            p.bind("<Enter>", lambda _e: self._paint(self.hover))
            p.bind("<Leave>", lambda _e: self._paint(self.base))

    def _paint(self, col):
        for p in self.parts:
            p.configure(bg=col)


class Slider(tk.Canvas):
    """Logaritmik adımlı hız sınırı kaydırıcısı."""

    def __init__(self, master, app, value, color, on_move, on_commit):
        self.app = app
        super().__init__(master, height=int(24 * app.s), bg=C["surface"], highlightthickness=0, cursor="hand2")
        self.color, self.on_move, self.on_commit = color, on_move, on_commit
        self.idx, self.active = self.nearest(value), True
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Button-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", lambda _e: self.on_commit(STOPS[self.idx]))

    @staticmethod
    def nearest(v):
        if not v:
            return STOPS.index(MB)
        return min(range(len(STOPS)), key=lambda i: abs(math.log(STOPS[i] / v)))

    def set_value(self, v):
        self.idx = self.nearest(v)
        self.redraw()

    def _geom(self):
        pad = 9 * self.app.s
        return pad, self.winfo_width() - 2 * pad

    def _drag(self, e):
        pad, span = self._geom()
        i = max(0, min(len(STOPS) - 1, round((e.x - pad) / max(span, 1) * (len(STOPS) - 1))))
        if i != self.idx or not self.active:
            self.idx = i
            self.on_move(STOPS[i])
            self.redraw()

    def redraw(self):
        self.delete("all")
        s = self.app.s
        pad, span = self._geom()
        if span < 20:
            return
        y = self.winfo_height() / 2
        col = self.color if self.active else C["faint"]
        kx = pad + span * self.idx / (len(STOPS) - 1)
        round_rect(self, pad, y - 2 * s, pad + span, y + 2 * s, 2 * s, fill=C["line"], outline="")
        if self.active:
            round_rect(self, pad, y - 2 * s, kx, y + 2 * s, 2 * s, fill=col, outline="")
        for i in range(len(STOPS)):
            x = pad + span * i / (len(STOPS) - 1)
            if abs(x - kx) > 4:
                self.create_oval(x - 1.5 * s, y - 1.5 * s, x + 1.5 * s, y + 1.5 * s,
                                 fill=C["surface"] if (self.active and i < self.idx) else C["faint"], outline="")
        r = 7 * s
        self.create_oval(kx - r, y - r, kx + r, y + r, fill=C["surface"], outline=col, width=max(2, 2 * s))


class HeroCard(tk.Canvas):
    def __init__(self, master, app, label, color):
        super().__init__(master, bg=C["bg"], highlightthickness=0, bd=0, height=int(118 * app.s))
        self.app, self.label, self.color = app, label, color
        self.value, self.sub, self.series = "—", "", []
        self.bind("<Configure>", lambda _e: self.render())

    def update_data(self, value, sub, series):
        self.value, self.sub, self.series = value, sub, series
        self.render()

    def render(self):
        self.delete("all")
        W, H, s, F = self.winfo_width(), self.winfo_height(), self.app.s, self.app.F
        if W < 60:
            return
        round_rect(self, 1, 1, W - 1, H - 1, 10 * s, fill=C["surface"], outline=C["line"])
        self.create_oval(18 * s, 19 * s, 25 * s, 26 * s, fill=self.color, outline="")
        self.create_text(32 * s, 22 * s, text=self.label, font=F.caps, fill=C["muted"], anchor="w")
        self.create_text(18 * s, 52 * s, text=self.value, font=F.big, fill=C["text"], anchor="w")
        self.create_text(W - 18 * s, 22 * s, text=self.sub, font=F.tiny, fill=C["muted"], anchor="e")
        data = self.series[-120:]
        x0, x1, y0, y1 = 2 * s, W - 2 * s, H * 0.62, H - 10 * s
        if len(data) >= 2:
            peak = max(max(data), 1.0)
            step = (x1 - x0) / 119
            start = x1 - (len(data) - 1) * step
            pts = [(start + i * step, y1 - (y1 - y0) * (v / peak)) for i, v in enumerate(data)]
            flat = [c for p in pts for c in p]
            self.create_polygon([start, y1] + flat + [pts[-1][0], y1], fill=mix(self.color, C["surface"], 0.86),
                                outline="")
            self.create_line(flat, fill=self.color, width=max(1, 1.5 * s), smooth=True)


class RowList(tk.Canvas):
    def __init__(self, master, app, empty_text):
        super().__init__(master, bg=C["surface"], highlightthickness=0, bd=0)
        self.app, self.empty_text = app, empty_text
        self.items, self.sel, self.hover, self.off = [], None, None, 0
        self.rh = int((54 if app.density == "rahat" else 38) * app.s)
        self.on_select = self.on_context = None
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda _e: self._set_hover(None))
        self.bind("<Button-1>", self._click)
        self.bind("<Button-3>", self._rclick)

    def set_items(self, items):
        self.items = items
        self._clamp()
        self.redraw()

    def _clamp(self):
        self.off = min(max(0, self.off), max(0, len(self.items) * self.rh - self.winfo_height()))

    def _wheel(self, e):
        self.off -= (e.delta / 120) * self.rh * 1.5
        self._clamp()
        self.redraw()

    def _index(self, y):
        i = int((y + self.off) // self.rh)
        return i if 0 <= i < len(self.items) else None

    def _set_hover(self, key):
        if key != self.hover:
            self.hover = key
            self.redraw()

    def _motion(self, e):
        i = self._index(e.y)
        self._set_hover(self.items[i]["key"] if i is not None else None)

    def _click(self, e):
        i = self._index(e.y)
        if self.on_select:
            self.on_select(self.items[i]["key"] if i is not None else None)

    def _rclick(self, e):
        i = self._index(e.y)
        if i is not None and self.on_context:
            self.on_context(self.items[i]["key"], e)

    @staticmethod
    def columns(W, s):
        rule_w, rate_w = int(150 * s), int(118 * s)
        x_rule = W - rule_w - 16 * s
        x_up = x_rule - rate_w - 24 * s
        x_down = x_up - rate_w - 24 * s
        return x_down, x_up, x_rule, rate_w

    def redraw(self):
        self.delete("all")
        W, H = self.winfo_width(), self.winfo_height()
        if W < 100:
            return
        s, F, rh = self.app.s, self.app.F, self.rh
        compact = self.app.density != "rahat"
        if not self.items:
            self.create_text(W / 2, H / 2 - 10 * s, text=self.empty_text, font=F.body, fill=C["muted"],
                             justify="center")
            return
        x_down, x_up, x_rule, rate_w = self.columns(W, s)
        title_w = x_down - 76 * s
        peak = max([max(it["down"], it["up"]) for it in self.items] + [KB])
        first = int(self.off // rh)
        for i in range(first, min(len(self.items), first + int(H // rh) + 2)):
            it = self.items[i]
            y = i * rh - self.off
            mid = y + rh / 2
            if it["key"] == self.sel:
                self.create_rectangle(0, y, W, y + rh, fill=mix(C["accent"], C["surface"], 0.9), outline="")
                self.create_rectangle(0, y, 2 * s, y + rh, fill=C["accent"], outline="")
            elif it["key"] == self.hover:
                self.create_rectangle(0, y, W, y + rh, fill=C["hover"], outline="")
            if i < len(self.items) - 1:
                self.create_line(20 * s, y + rh, W - 20 * s, y + rh, fill=C["line"])
            self.create_image(int(34 * s), mid, image=it["icon"])
            tcol = C["muted"] if it.get("dim") else C["text"]
            if compact:
                self.create_text(58 * s, mid, text=fit(it["title"], F.bodyb, title_w), font=F.bodyb, fill=tcol,
                                 anchor="w")
            else:
                self.create_text(58 * s, mid - 9 * s, text=fit(it["title"], F.bodyb, title_w), font=F.bodyb,
                                 fill=tcol, anchor="w")
                self.create_text(58 * s, mid + 10 * s, text=fit(it["sub"], F.tiny, title_w), font=F.tiny,
                                 fill=C["muted"], anchor="w")
            for x, val, col in ((x_down, it["down"], C["down"]), (x_up, it["up"], C["up"])):
                live = val >= KB
                ty = mid - (5 if compact else 7) * s
                self.create_text(x + rate_w, ty, text=it["fmt"](val), font=F.small,
                                 fill=C["text"] if live else C["faint"], anchor="e")
                by = mid + (7 if compact else 9) * s
                self.create_line(x, by, x + rate_w, by, fill=C["line"], width=max(1, 2 * s), capstyle="round")
                frac = math.sqrt(min(val / peak, 1.0)) if val > 0 else 0
                if frac > 0.01:
                    self.create_line(x, by, x + max(3 * s, rate_w * frac), by, fill=col, width=max(1, 2 * s),
                                     capstyle="round")
            px = x_rule
            for text, col in it["pills"]:
                tw = F.tiny.measure(text) + 14 * s
                if px + tw > W - 8 * s:
                    break
                round_rect(self, px, mid - 9 * s, px + tw, mid + 9 * s, 9 * s,
                           fill=mix(col, C["surface"], 0.9), outline=mix(col, C["surface"], 0.5))
                self.create_text(px + tw / 2, mid, text=text, font=F.tiny, fill=col)
                px += tw + 6 * s
        total = len(self.items) * rh
        if total > H:
            th = max(30 * s, H * H / total)
            ty = (H - th) * self.off / (total - H)
            round_rect(self, W - 5 * s, ty + 2, W - 2 * s, ty + th - 2, 2 * s, fill=C["faint"], outline="")


# ---------------------------------------------------------------------------
# Uygulama
# ---------------------------------------------------------------------------
class App:
    def __init__(self, root):
        self.root = root
        cfg = load_config()
        self.rules = cfg["rules"]
        self.unit = cfg["unit"]
        self.limiter_on, self.blocker_on = cfg["limiter"], cfg["blocker"]
        self.theme = cfg["theme"] if cfg["theme"] in THEMES else "gece"
        self.density = cfg["density"] if cfg["density"] in ("rahat", "kompakt") else "rahat"
        C.update(THEMES[self.theme])
        self.host = socket.gethostname().upper()
        self.s = root.winfo_fpixels("1i") / 96.0
        self.F = Fonts(root)
        self.icon_px = max(16, int(round(22 * self.s)))
        self.big_px = max(32, int(round(40 * self.s)))

        root.title(APP_NAME)
        root.geometry(cfg["geometry"] or f"{int(1320 * self.s)}x{int(860 * self.s)}")
        root.minsize(int(1060 * self.s), int(660 * self.s))
        self._logo = {n: ImageTk.PhotoImage(draw_mimas(n)) for n in (16, 28, 32, 48, 64)}
        try:
            root.iconphoto(True, self._logo[64], self._logo[32], self._logo[16])
        except Exception:
            pass

        self.conns = ConnTable()
        self.stats = Stats()
        self.engine = Engine(self.conns, self.stats)
        self.rate_app, self.rate_flow, self.rate_net = {}, {}, ((0, 0), (0, 0))
        self.hist = collections.defaultdict(lambda: collections.deque(maxlen=HIST))
        self.tot = collections.defaultdict(lambda: [0.0, 0.0])
        self.icons, self.big_icons, self.descs, self._gcache = {}, {}, {}, {}
        self.sel, self.page, self.filter = None, "activity", "all"
        self.live, self._toast_job = {}, None

        self.build_ui()
        self.apply_rules(save=False)

        threading.Thread(target=self.conns.run, daemon=True).start()
        try:
            self.engine.start()
        except Exception as e:
            messagebox.showerror(APP_NAME, f"{e}\n\nOlası nedenler:\n"
                                           " • Program yönetici olarak çalışmıyor\n"
                                           " • Antivirüs WinDivert sürücüsünü engelledi\n"
                                           " • 'Çekirdek yalıtımı / Bellek bütünlüğü' sürücüyü engelliyor")
            root.destroy()
            return
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.bind("<Control-f>", lambda _e: self.search_entry.focus_set())
        root.bind("<Escape>", lambda _e: self.select(None))
        root.after(1000, self.tick)

    # -------------------------------------------------------------- tema
    def glyph(self, name):
        return GLYPH[name] if self.F.icon_family else GLYPH_FALLBACK[name]

    def build_ui(self):
        for w in self.root.winfo_children():
            w.destroy()
        self._gcache.clear()
        self.live = {}
        self.root.configure(bg=C["bg"])
        self._ttk_style()
        self._build()
        dark_titlebar(self.root, C["dark"])
        self.show_page(self.page)

    def set_theme(self, key):
        if key == self.theme:
            return
        self.theme = key
        C.update(THEMES[key])
        self.icons.clear()
        self.big_icons.clear()
        self.save()
        self.build_ui()
        self.toast_msg(f"Tema: {THEMES[key]['name']}")

    def set_density(self, d):
        self.density = d
        self.save()
        self.build_ui()

    def _ttk_style(self):
        st = ttk.Style(self.root)
        st.theme_use("clam")
        st.configure("Conn.Treeview", background=C["surface"], fieldbackground=C["surface"],
                     foreground=C["text"], rowheight=int(24 * self.s), borderwidth=0, font=self.F.mono)
        st.map("Conn.Treeview", background=[("selected", mix(C["accent"], C["surface"], 0.85))],
               foreground=[("selected", C["text"])])
        st.configure("Conn.Treeview.Heading", background=C["surface"], foreground=C["muted"], relief="flat",
                     borderwidth=0, font=self.F.caps, padding=(2, 4))
        st.map("Conn.Treeview.Heading", background=[("active", C["surface"])])
        st.layout("Conn.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        st.configure("Dark.Vertical.TScrollbar", background=C["surface2"], troughcolor=C["surface"],
                     bordercolor=C["surface"], lightcolor=C["surface2"], darkcolor=C["surface2"],
                     arrowcolor=C["muted"], gripcount=0)

    def entry(self, parent, var, width=8):
        return tk.Entry(parent, textvariable=var, width=width, font=self.F.body, bg=C["surface2"], fg=C["text"],
                        insertbackground=C["accent"], relief="flat", highlightthickness=1,
                        highlightbackground=C["line"], highlightcolor=C["accent"])

    def label(self, parent, text="", font=None, fg=None, bg=None, **kw):
        return tk.Label(parent, text=text, font=font or self.F.body, fg=fg or C["text"], bg=bg or C["surface"], **kw)

    def caps(self, parent, text, bg=None):
        lb = self.label(parent, text.upper(), self.F.caps, C["muted"], bg)
        lb.pack(anchor="w", pady=(0, int(8 * self.s)))
        return lb

    # -------------------------------------------------------------- yerleşim
    def _build(self):
        s, F = self.s, self.F
        side = tk.Frame(self.root, bg=C["side"], width=int(76 * s))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Frame(self.root, bg=C["line"], width=1).pack(side="left", fill="y")
        tk.Label(side, image=self._logo[48], bg=C["side"]).pack(pady=(int(18 * s), int(22 * s)))
        self.nav = {}
        for key, text in (("activity", "Aktivite"), ("rules", "Kurallar"), ("settings", "Ayarlar"),
                          ("about", "Hakkında")):
            self.nav[key] = self._nav_item(side, key, text)
        self.side_status = tk.Label(side, text="", font=F.tiny, fg=C["muted"], bg=C["side"], justify="center")
        self.side_status.pack(side="bottom", pady=int(16 * s))

        content = tk.Frame(self.root, bg=C["bg"])
        content.pack(side="left", fill="both", expand=True)
        self.content = content

        head = tk.Frame(content, bg=C["bg"])
        head.pack(fill="x", padx=int(28 * s), pady=(int(22 * s), int(16 * s)))
        tl = tk.Frame(head, bg=C["bg"])
        tl.pack(side="left")
        self.page_title = tk.Label(tl, text="", font=F.title, fg=C["text"], bg=C["bg"])
        self.page_title.pack(anchor="w")
        self.page_sub = tk.Label(tl, text="", font=F.small, fg=C["muted"], bg=C["bg"])
        self.page_sub.pack(anchor="w", pady=(int(2 * s), 0))

        right = tk.Frame(head, bg=C["bg"])
        right.pack(side="right")
        sb = tk.Frame(right, bg=C["surface"], highlightthickness=1, highlightbackground=C["line"],
                      highlightcolor=C["accent"])
        sb.pack(side="right")
        tk.Label(sb, text=self.glyph("search"), font=F.icon_s, fg=C["muted"], bg=C["surface"]).pack(
            side="left", padx=(int(10 * s), int(6 * s)))
        self.search_var = tk.StringVar()
        self.search_entry = tk.Entry(sb, textvariable=self.search_var, width=24, font=F.small, bg=C["surface"],
                                     fg=C["text"], insertbackground=C["accent"], relief="flat",
                                     highlightthickness=0)
        self.search_entry.pack(side="left", ipady=int(5 * s), padx=(0, int(10 * s)))
        ph = tk.Label(sb, text="Uygulama ara  ·  Ctrl+F", font=F.small, fg=C["faint"], bg=C["surface"])

        def placeholder(*_):
            if self.search_var.get() or self.root.focus_get() is self.search_entry:
                ph.place_forget()
            else:
                ph.place(in_=self.search_entry, x=0, rely=0.5, anchor="w")

        ph.bind("<Button-1>", lambda _e: self.search_entry.focus_set())
        self.search_entry.bind("<FocusIn>", placeholder, add="+")
        self.search_entry.bind("<FocusOut>", placeholder, add="+")
        self.search_var.trace_add("write", lambda *_: (placeholder(), self.refresh()))
        self.root.after(50, placeholder)

        body = tk.Frame(content, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=int(28 * s), pady=(0, int(22 * s)))
        self.detail = card(body, width=int(400 * s))
        self.detail.pack(side="right", fill="y", padx=(int(18 * s), 0))
        self.detail.pack_propagate(False)
        self.pages_frame = tk.Frame(body, bg=C["bg"])
        self.pages_frame.pack(side="left", fill="both", expand=True)
        self.pages = {"activity": self._page_activity(), "rules": self._page_rules(),
                      "settings": self._page_settings(), "about": self._page_about()}

        self.toast = tk.Label(content, text="", font=F.small, bg=C["text"], fg=C["bg"],
                              padx=int(16 * s), pady=int(9 * s))
        self.menu = tk.Menu(self.root, tearoff=0, bg=C["surface"], fg=C["text"], activebackground=C["accent"],
                            activeforeground=C["on_accent"], bd=1, font=F.small, relief="flat")

    def _nav_item(self, parent, key, text):
        s, F = self.s, self.F
        fr = tk.Frame(parent, bg=C["side"], cursor="hand2")
        fr.pack(fill="x", padx=int(10 * s), pady=int(2 * s))
        g = tk.Label(fr, text=self.glyph(key), font=F.icon, fg=C["muted"], bg=C["side"])
        g.pack(pady=(int(8 * s), 0))
        t = tk.Label(fr, text=text, font=F.tiny, fg=C["muted"], bg=C["side"])
        t.pack(pady=(int(2 * s), int(8 * s)))
        for w in (fr, g, t):
            w.bind("<Button-1>", lambda _e: self.show_page(key))
        return fr, g, t

    def show_page(self, key):
        self.page = key
        for k, (fr, g, t) in self.nav.items():
            on = k == key
            bg = mix(C["accent"], C["side"], 0.86) if on else C["side"]
            for w in (fr, g, t):
                w.configure(bg=bg)
            g.configure(fg=C["accent"] if on else C["muted"])
            t.configure(fg=C["text"] if on else C["muted"])
        for k, fr in self.pages.items():
            if k == key:
                fr.pack(fill="both", expand=True)
            else:
                fr.pack_forget()
        titles = {"activity": ("Aktivite", f"{self.host}  ·  canlı ağ trafiği"),
                  "rules": ("Kurallar", "Kaydedilmiş hız sınırı ve engelleme kuralları"),
                  "settings": ("Ayarlar", "Görünüm ve tercihler"),
                  "about": ("Hakkında", f"{APP_NAME} {APP_VERSION}")}
        self.page_title.configure(text=titles[key][0])
        self.page_sub.configure(text=titles[key][1])
        if key in ("about", "settings"):
            self.detail.pack_forget()
        elif not self.detail.winfo_ismapped():
            self.detail.pack(side="right", fill="y", padx=(int(18 * self.s), 0), before=self.pages_frame)
        self.refresh()
        self.build_detail()

    # ---- sayfalar
    def _page_activity(self):
        s, F = self.s, self.F
        pg = tk.Frame(self.pages_frame, bg=C["bg"])
        hero = tk.Frame(pg, bg=C["bg"])
        hero.pack(fill="x", pady=(0, int(18 * s)))
        for i in range(3):
            hero.columnconfigure(i, weight=1, uniform="hero")
        self.card_down = HeroCard(hero, self, "İNDİRME", C["down"])
        self.card_down.grid(row=0, column=0, sticky="ew", padx=(0, int(14 * s)))
        self.card_up = HeroCard(hero, self, "YÜKLEME", C["up"])
        self.card_up.grid(row=0, column=1, sticky="ew", padx=(0, int(14 * s)))

        guard = card(hero, height=int(118 * s) - 2)
        guard.grid(row=0, column=2, sticky="nsew")
        guard.pack_propagate(False)
        gi = tk.Frame(guard, bg=C["surface"])
        gi.pack(fill="both", expand=True, padx=int(18 * s), pady=int(14 * s))
        self.label(gi, "KORUMA", F.caps, C["muted"]).pack(anchor="w", pady=(0, int(8 * s)))
        self.sw_limiter, self.lbl_limiter = self._guard_row(gi, "Sınırlayıcı", self.limiter_on, C["limit"],
                                                            lambda v: self.set_master("limiter", v))
        self.sw_blocker, self.lbl_blocker = self._guard_row(gi, "Engelleyici", self.blocker_on, C["block"],
                                                            lambda v: self.set_master("blocker", v))

        lc = card(pg)
        lc.pack(fill="both", expand=True)
        bar = tk.Frame(lc, bg=C["surface"])
        bar.pack(fill="x", padx=int(20 * s), pady=(int(16 * s), int(10 * s)))
        self.label(bar, "Uygulamalar", F.h2).pack(side="left")
        self.list_count = self.label(bar, "", F.small, C["muted"])
        self.list_count.pack(side="left", padx=int(10 * s), pady=(int(3 * s), 0))
        Segmented(bar, self, [("all", "Tümü"), ("active", "Aktif"), ("ruled", "Kurallı"),
                              ("offline", "Çevrimdışı")], self.filter, self.set_filter).pack(side="right")
        cols = tk.Canvas(lc, bg=C["surface"], height=int(26 * s), highlightthickness=0)
        cols.pack(fill="x")
        cols.bind("<Configure>", lambda _e: self._draw_cols(cols))
        self.list_act = RowList(lc, self, "Ağ trafiği olan uygulama bekleniyor…")
        self.list_act.pack(fill="both", expand=True, pady=(0, int(6 * s)))
        self.list_act.on_select, self.list_act.on_context = self.select, self.context_menu
        return pg

    def _draw_cols(self, cv):
        cv.delete("all")
        W, s, F = cv.winfo_width(), self.s, self.F
        x_down, x_up, x_rule, rate_w = RowList.columns(W, s)
        cv.create_line(20 * s, 25 * s, W - 20 * s, 25 * s, fill=C["line"])
        for x, t, a in ((58 * s, "AD", "w"), (x_down + rate_w, "İNDİRME", "e"), (x_up + rate_w, "YÜKLEME", "e"),
                        (x_rule, "KURAL", "w")):
            cv.create_text(x, 12 * s, text=t, font=F.caps, fill=C["faint"], anchor=a)

    def _guard_row(self, parent, text, value, color, cmd):
        s = self.s
        row = tk.Frame(parent, bg=C["surface"])
        row.pack(fill="x", pady=int(4 * s))
        Switch(row, s, value, cmd, color=color).pack(side="left")
        self.label(row, text, self.F.body).pack(side="left", padx=int(10 * s))
        lbl = self.label(row, "", self.F.tiny, C["muted"])
        lbl.pack(side="right")
        return None, lbl

    def _page_rules(self):
        s, F = self.s, self.F
        pg = tk.Frame(self.pages_frame, bg=C["bg"])
        bar = tk.Frame(pg, bg=C["bg"])
        bar.pack(fill="x", pady=(0, int(14 * s)))
        Button(bar, self, "Program seç", self.add_rule_browse, icon="add", kind="primary").pack(side="left")
        Button(bar, self, "Ada göre ekle", self.add_rule_name, icon="edit").pack(side="left", padx=int(8 * s))
        tk.Label(bar, text="Kurallar exe adına bağlıdır; programın tüm süreçleri birlikte sınırlanır.",
                 font=F.small, fg=C["muted"], bg=C["bg"]).pack(side="left", padx=int(12 * s))
        lc = card(pg)
        lc.pack(fill="both", expand=True)
        self.list_rules = RowList(lc, self, "Henüz kural yok.\nAktivite'den bir uygulama seçin veya "
                                            "“Program seç” ile ekleyin.")
        self.list_rules.pack(fill="both", expand=True, pady=int(6 * s))
        self.list_rules.on_select, self.list_rules.on_context = self.select, self.context_menu
        return pg

    def _page_settings(self):
        s, F = self.s, self.F
        pg = tk.Frame(self.pages_frame, bg=C["bg"])
        tc = card(pg)
        tc.pack(fill="x")
        ti = tk.Frame(tc, bg=C["surface"])
        ti.pack(fill="x", padx=int(24 * s), pady=int(20 * s))
        self.label(ti, "Tema", F.h2).pack(anchor="w")
        self.label(ti, "Arayüzün renk paletini seçin. Seçim anında uygulanır ve hatırlanır.", F.small,
                   C["muted"]).pack(anchor="w", pady=(int(2 * s), int(16 * s)))
        grid = tk.Frame(ti, bg=C["surface"])
        grid.pack(fill="x")
        for i, key in enumerate(THEMES):
            grid.columnconfigure(i, weight=1, uniform="th")
            self._theme_card(grid, key).grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else int(12 * s), 0))

        oc = card(pg)
        oc.pack(fill="x", pady=(int(18 * s), 0))
        oi = tk.Frame(oc, bg=C["surface"])
        oi.pack(fill="x", padx=int(24 * s), pady=int(20 * s))
        self.label(oi, "Tercihler", F.h2).pack(anchor="w", pady=(0, int(12 * s)))
        rows = (("Hız birimi", "Listelerde ve grafiklerde kullanılacak birim.",
                 Segmented, ([("otobayt", "Bayt"), ("otobit", "Bit"), ("KB/s", "KB/s"), ("MB/s", "MB/s")],
                             self.unit, self.set_unit)),
                ("Liste yoğunluğu", "Rahat: iki satırlı ayrıntı. Kompakt: daha çok uygulama tek ekranda.",
                 Segmented, ([("rahat", "Rahat"), ("kompakt", "Kompakt")], self.density, self.set_density)))
        for i, (title, desc, cls, args) in enumerate(rows):
            if i:
                divider(oi, s, 10)
            r = tk.Frame(oi, bg=C["surface"])
            r.pack(fill="x")
            tt = tk.Frame(r, bg=C["surface"])
            tt.pack(side="left")
            self.label(tt, title, F.bodyb).pack(anchor="w")
            self.label(tt, desc, F.small, C["muted"]).pack(anchor="w")
            cls(r, self, *args).pack(side="right")
        divider(oi, s, 10)
        r = tk.Frame(oi, bg=C["surface"])
        r.pack(fill="x")
        tt = tk.Frame(r, bg=C["surface"])
        tt.pack(side="left")
        self.label(tt, "Ayar dosyası", F.bodyb).pack(anchor="w")
        self.label(tt, CONFIG_DIR, F.small, C["muted"]).pack(anchor="w")
        Button(r, self, "Klasörü aç", lambda: os.startfile(CONFIG_DIR) if os.path.isdir(CONFIG_DIR) else None,
               icon="folder").pack(side="right")
        return pg

    def _theme_card(self, parent, key):
        s, F, T = self.s, self.F, THEMES[key]
        on = key == self.theme
        w, h = int(190 * s), int(118 * s)
        fr = tk.Frame(parent, bg=C["surface"], cursor="hand2")
        cv = tk.Canvas(fr, height=h, bg=C["surface"], highlightthickness=0, cursor="hand2")
        cv.pack(fill="x")

        def draw(_e=None):
            cv.delete("all")
            W = cv.winfo_width()
            if W < 40:
                return
            round_rect(cv, 1, 1, W - 1, h - 1, 10 * s, fill=T["bg"],
                       outline=C["accent"] if on else C["line"], width=2 if on else 1)
            cv.create_rectangle(8 * s, 8 * s, 22 * s, h - 8 * s, fill=T["side"], outline="")
            cv.create_oval(11 * s, 12 * s, 19 * s, 20 * s, fill=T["accent"], outline="")
            cw = (W - 44 * s) / 2
            for j, col in enumerate((T["down"], T["up"])):
                x = 30 * s + j * (cw + 6 * s)
                round_rect(cv, x, 10 * s, x + cw, 38 * s, 4 * s, fill=T["surface"], outline=T["line"])
                pts = []
                for k in range(9):
                    pts += [x + 4 * s + (cw - 8 * s) * k / 8,
                            34 * s - (8 + 10 * abs(math.sin(k * 1.3 + j))) * s * 0.6]
                cv.create_line(pts, fill=col, width=max(1, 1.2 * s), smooth=True)
                cv.create_rectangle(x + 5 * s, 15 * s, x + 25 * s, 18 * s, fill=T["text"], outline="")
            round_rect(cv, 30 * s, 44 * s, W - 8 * s, h - 8 * s, 4 * s, fill=T["surface"], outline=T["line"])
            for k in range(4):
                y = 52 * s + k * 15 * s
                if k == 1:
                    cv.create_rectangle(31 * s, y - 6 * s, W - 9 * s, y + 7 * s,
                                        fill=mix(T["accent"], T["surface"], 0.88), outline="")
                cv.create_rectangle(36 * s, y - 3 * s, 42 * s, y + 3 * s, fill=T["faint"], outline="")
                cv.create_rectangle(46 * s, y - 2 * s, 46 * s + (30 - k * 4) * s, y + 1 * s, fill=T["text"],
                                    outline="")
                bx = W - 70 * s
                cv.create_line(bx, y + 2 * s, bx + 26 * s, y + 2 * s, fill=T["line"], width=2 * s)
                cv.create_line(bx, y + 2 * s, bx + (24 - k * 5) * s, y + 2 * s, fill=T["down"], width=2 * s)
                cv.create_line(bx + 32 * s, y + 2 * s, bx + 58 * s, y + 2 * s, fill=T["line"], width=2 * s)
                cv.create_line(bx + 32 * s, y + 2 * s, bx + 32 * s + (12 + k * 3) * s, y + 2 * s, fill=T["up"],
                               width=2 * s)

        cv.bind("<Configure>", draw)
        tl = tk.Frame(fr, bg=C["surface"])
        tl.pack(fill="x", pady=(int(8 * s), 0))
        self.label(tl, T["name"], F.bodyb).pack(side="left")
        if on:
            self.label(tl, self.glyph("check"), F.icon_s, C["accent"]).pack(side="right")
        self.label(fr, T["desc"], F.tiny, C["muted"], anchor="w").pack(fill="x")
        for wdg in (fr, cv, tl, *tl.winfo_children(), *fr.winfo_children()):
            wdg.bind("<Button-1>", lambda _e, k=key: self.set_theme(k))
        return fr

    def _page_about(self):
        s, F = self.s, self.F
        pg = tk.Frame(self.pages_frame, bg=C["bg"])
        c = card(pg)
        c.pack(fill="both", expand=True)
        inner = tk.Frame(c, bg=C["surface"])
        inner.place(relx=0.5, rely=0.45, anchor="center")
        self._about_logo = ImageTk.PhotoImage(draw_mimas(int(150 * s)))
        tk.Label(inner, image=self._about_logo, bg=C["surface"]).pack()
        self.label(inner, APP_NAME, F.title).pack(pady=(int(8 * s), 0))
        self.label(inner, f"Sürüm {APP_VERSION}", F.small, C["muted"]).pack()
        self.label(inner, "Uygulama bazlı indirme/yükleme sınırlayıcı ve ağ engelleyici.\n"
                          "Adını, Satürn'ün Herschel kraterli uydusu Mimas'tan alır.",
                   F.body, justify="center").pack(pady=int(16 * s))
        self.label(inner, "Paket yakalama: WinDivert  ·  Süreç bilgisi: psutil  ·  Arayüz: Tkinter",
                   F.tiny, C["faint"]).pack()
        return pg

    # -------------------------------------------------------------- uygulama bilgisi
    def app_path(self, name):
        return self.conns.exe_by_name.get(name) or self.rules.get(name, {}).get("path", "")

    def app_desc(self, name):
        d = self.descs.get(name)
        if d is None:
            path = self.app_path(name)
            if not path:
                return self.rules.get(name, {}).get("desc") or name
            d = self.descs[name] = file_description(path) or name
        return d

    def _icon(self, name, size, cache):
        ic = cache.get(name)
        if ic is not None:
            return ic
        path = self.app_path(name)
        im = exe_icon(path, size) if path else None
        if im is None and name == UNKNOWN:
            im = draw_mimas(size, ring=False)
        if im is None:
            gen = self._generic(size)
            if path:
                cache[name] = gen
            return gen
        ic = cache[name] = ImageTk.PhotoImage(im)
        return ic

    def _generic(self, size):
        if size not in self._gcache:
            S = size * 4
            im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle([S * .1, S * .14, S * .9, S * .86], radius=S * .16, fill=C["surface2"],
                                outline=C["faint"], width=int(S * .05))
            d.rounded_rectangle([S * .1, S * .14, S * .9, S * .34], radius=S * .16, fill=C["faint"])
            self._gcache[size] = ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS))
        return self._gcache[size]

    def app_icon(self, name):
        return self._icon(name, self.icon_px, self.icons)

    def pills(self, name):
        r = self.rules.get(name)
        if not r:
            return []
        out = []
        dim = lambda col, on: col if on else C["faint"]
        bi, bo = r["block_in"], r["block_out"]
        if bi or bo:
            out.append(("Engelli" if bi and bo else "Gelen engelli" if bi else "Giden engelli",
                        dim(C["block"], self.blocker_on)))
        if r["down_on"] and r["down"]:
            out.append((f"↓ {fmt_limit(r['down'])}", dim(C["limit"], self.limiter_on)))
        if r["up_on"] and r["up"]:
            out.append((f"↑ {fmt_limit(r['up'])}", dim(C["limit"], self.limiter_on)))
        return out or [("Pasif", C["faint"])]

    # -------------------------------------------------------------- kurallar
    def apply_rules(self, save=True):
        eff = {}
        for n, r in self.rules.items():
            t = (r["down"] if self.limiter_on and r["down_on"] else 0,
                 r["up"] if self.limiter_on and r["up_on"] else 0,
                 self.blocker_on and r["block_in"], self.blocker_on and r["block_out"])
            if any(t):
                eff[n] = t
        self.engine.set_rules(eff)
        if save:
            self.save()
        if hasattr(self, "list_act"):
            self.refresh()

    def save(self):
        save_config({"rules": self.rules, "limiter": self.limiter_on, "blocker": self.blocker_on,
                     "unit": self.unit, "theme": self.theme, "density": self.density,
                     "geometry": self.root.geometry()})

    def set_master(self, which, value):
        if which == "limiter":
            self.limiter_on = value
        else:
            self.blocker_on = value
        self.apply_rules()
        self.toast_msg(f"{'Sınırlayıcı' if which == 'limiter' else 'Engelleyici'} "
                       f"{'açıldı' if value else 'kapatıldı'}")

    def set_unit(self, u):
        self.unit = u
        self.save()
        self.refresh()
        self.update_detail()

    def set_filter(self, f):
        self.filter = f
        self.list_act.off = 0
        self.refresh()

    def update_rule(self, name, **kw):
        r = dict(self.rules.get(name) or new_rule())
        r.update(kw)
        r["path"] = self.app_path(name) or r.get("path", "")
        r["desc"] = self.app_desc(name)
        if rule_empty(r):
            self.rules.pop(name, None)
        else:
            self.rules[name] = r
        self.apply_rules()

    def reset_rules(self, name):
        if self.rules.pop(name, None) is not None:
            self.apply_rules()
            self.build_detail()
            self.toast_msg(f"{self.app_desc(name)}: kurallar sıfırlandı")

    def add_rule_browse(self):
        path = filedialog.askopenfilename(title="Program seç", filetypes=[("Programlar", "*.exe")])
        if path:
            path = os.path.normpath(path)
            name = os.path.basename(path).lower()
            self.conns.exe_by_name.setdefault(name, path)
            self._new_rule(name, path)

    def add_rule_name(self):
        name = simpledialog.askstring(APP_NAME, "Uygulamanın exe adı (ör. steam.exe):", parent=self.root)
        if name and name.strip():
            name = name.strip().lower()
            self._new_rule(name if "." in name else name + ".exe", "")

    def _new_rule(self, name, path):
        if name not in self.rules:
            r = new_rule()
            r.update(path=path, down=MB, desc=self.app_desc(name))
            self.rules[name] = r
            self.save()
        self.refresh()
        self.select(name)
        self.toast_msg("Kural eklendi — sağ panelden sınırı etkinleştirin")

    def kill_connections(self, name):
        n = 0
        for key in list(self.conns.by_name.get(name, [])):
            f = self.conns.flows.get(key)
            if f and key[0] == 6 and f[2]:
                n += kill_tcp(f[1], key[1], f[2], f[3])
        self.conns._kick.set()
        self.toast_msg(f"{self.app_desc(name)}: {n} bağlantı kesildi")

    def open_location(self, name):
        path = self.app_path(name)
        if path and os.path.exists(path):
            subprocess.Popen(["explorer", "/select,", path])

    def context_menu(self, name, e):
        self.select(name)
        if name == UNKNOWN:
            return
        m = self.menu
        m.delete(0, "end")
        r = self.rules.get(name) or new_rule()
        full = r["block_in"] and r["block_out"]
        m.add_command(label="   İndirmeyi 1 MB/s ile sınırla   ",
                      command=lambda: self.update_rule(name, down=MB, down_on=True))
        m.add_command(label="   İndirme sınırını kaldır", command=lambda: self.update_rule(name, down_on=False))
        m.add_separator()
        m.add_command(label="   Engellemeyi kaldır" if full else "   İnterneti tamamen engelle",
                      command=lambda: self.update_rule(name, block_in=not full, block_out=not full))
        m.add_command(label="   Bağlantıları kes", command=lambda: self.kill_connections(name))
        m.add_separator()
        m.add_command(label="   Dosya konumunu aç", command=lambda: self.open_location(name))
        m.add_command(label="   Kuralları sıfırla", command=lambda: self.reset_rules(name))
        m.tk_popup(e.x_root, e.y_root)

    def toast_msg(self, msg):
        self.toast.configure(text=msg)
        self.toast.place(relx=0.5, rely=1.0, y=-int(28 * self.s), anchor="s")
        self.toast.lift()
        if self._toast_job:
            self.root.after_cancel(self._toast_job)
        toast = self.toast
        self._toast_job = self.root.after(2600, lambda: toast.winfo_exists() and toast.place_forget())

    def select(self, name):
        if name == self.sel:
            return
        self.sel = name
        self.list_act.sel = self.list_rules.sel = name
        self.list_act.redraw()
        self.list_rules.redraw()
        self.build_detail()

    # -------------------------------------------------------------- veri
    def tick(self):
        self.root.after(1000, self.tick)
        dt, app, flow, net = self.stats.snapshot()
        self.rate_app = {k: (v[0] / dt, v[1] / dt) for k, v in app.items()}
        self.rate_flow = {k: (v[0] / dt, v[1] / dt) for k, v in flow.items()}
        self.rate_net = tuple((x[0] / dt, x[1] / dt) for x in net)

        def push(key, bi, bo):
            self.hist[key].append((bi / dt, bo / dt))
            t = self.tot[key]
            t[0] += bi
            t[1] += bo

        push("root", net[0][0] + net[1][0], net[0][1] + net[1][1])
        push("inet", *net[0])
        push("local", *net[1])
        for name in set(app) | {k for k in self.hist if k not in ("root", "inet", "local")}:
            push(name, *app.get(name, (0, 0)))
        self.refresh()
        self.update_detail()

    def total_rate(self):
        (a, b), (c, d) = self.rate_net
        return a + c, b + d

    def refresh(self):
        if not hasattr(self, "list_act") or not self.list_act.winfo_exists():
            return
        fmt = lambda v: fmt_rate(v, self.unit)
        d, u = self.total_rate()
        h, t = list(self.hist["root"]), self.tot["root"]
        self.card_down.update_data(fmt(d), f"toplam {fmt_size(t[0])}", [x[0] for x in h])
        self.card_up.update_data(fmt(u), f"toplam {fmt_size(t[1])}", [x[1] for x in h])
        nlim = sum(1 for r in self.rules.values() if (r["down_on"] and r["down"]) or (r["up_on"] and r["up"]))
        nblk = sum(1 for r in self.rules.values() if r["block_in"] or r["block_out"])
        self.lbl_limiter.configure(text=f"{nlim} kural")
        self.lbl_blocker.configure(text=f"{nblk} kural")
        self.side_status.configure(text=f"↓ {fmt(d)}\n↑ {fmt(u)}")

        online = set(self.conns.by_name)
        active = {n for n, r in self.rate_app.items() if r[0] >= 1 or r[1] >= 1}
        q = self.search_var.get().strip().lower()

        def item(name):
            dn, up = self.rate_app.get(name, (0, 0))
            nconn = len(self.conns.by_name.get(name, []))
            sub = name if name != UNKNOWN else "uygulamaya eşlenemeyen trafik"
            sub += f"  ·  {nconn} bağlantı" if nconn else ("" if name in active else "  ·  çevrimdışı")
            return {"key": name, "title": self.app_desc(name), "sub": sub, "icon": self.app_icon(name),
                    "down": dn, "up": up, "fmt": fmt, "pills": self.pills(name),
                    "dim": name not in online and name not in active}

        match = lambda n: not q or q in n or q in self.app_desc(n).lower()
        if self.page == "activity":
            f = self.filter
            names = (active if f == "active" else set(self.rules) if f == "ruled"
                     else set(self.rules) - online - active if f == "offline" else online | active | set(self.rules))
            names = sorted((n for n in names if match(n)),
                           key=lambda n: (-sum(self.rate_app.get(n, (0, 0))), self.app_desc(n).lower()))
            self.list_act.set_items([item(n) for n in names])
            self.list_count.configure(text=f"{len(names)}")
        elif self.page == "rules":
            names = sorted((n for n in self.rules if match(n)), key=lambda n: self.app_desc(n).lower())
            self.list_rules.set_items([item(n) for n in names])

    # -------------------------------------------------------------- detay paneli
    def build_detail(self):
        for w in self.detail.winfo_children():
            w.destroy()
        self.live = {}
        if self.page in ("about", "settings"):
            return
        if self.sel is None:
            self._detail_overview()
        else:
            self._detail_app(self.sel)
        self.update_detail()

    def _body(self):
        s = self.s
        b = tk.Frame(self.detail, bg=C["surface"])
        b.pack(fill="both", expand=True, padx=int(22 * s), pady=int(20 * s))
        return b

    def _graph(self, parent, key):
        s, F = self.s, self.F
        gh = tk.Frame(parent, bg=C["surface"])
        gh.pack(fill="x", pady=(0, int(8 * s)))
        self.label(gh, "SON 10 DAKİKA", F.caps, C["muted"]).pack(side="left")
        up = self.label(gh, "", F.tiny, C["up"])
        up.pack(side="right")
        dn = self.label(gh, "", F.tiny, C["down"])
        dn.pack(side="right", padx=int(10 * s))
        self.live["g_down"], self.live["g_up"] = dn, up
        cv = tk.Canvas(parent, bg=C["surface"], height=int(92 * s), highlightthickness=0)
        cv.pack(fill="x")
        cv.bind("<Configure>", lambda _e: self.draw_graph(cv, key))
        self.live["graph"] = (cv, key)

    def _detail_overview(self):
        s, F = self.s, self.F
        b = self._body()
        top = tk.Frame(b, bg=C["surface"])
        top.pack(fill="x")
        tk.Label(top, image=self._logo[32], bg=C["surface"]).pack(side="left")
        tt = tk.Frame(top, bg=C["surface"])
        tt.pack(side="left", padx=int(12 * s))
        self.label(tt, self.host, F.h2).pack(anchor="w")
        self.label(tt, "Sistem geneli", F.small, C["muted"]).pack(anchor="w")
        divider(b, s, 16)
        self.caps(b, "Ağ dağılımı")
        for key, label in (("inet", "Internet"), ("local", "Yerel ağ")):
            row = tk.Frame(b, bg=C["surface"])
            row.pack(fill="x", pady=int(5 * s))
            self.label(row, self.glyph("globe" if key == "inet" else "home"), F.icon_s, C["muted"]).pack(side="left")
            self.label(row, label).pack(side="left", padx=int(10 * s))
            v = self.label(row, "", F.small, C["muted"])
            v.pack(side="right")
            self.live[f"net_{key}"] = v
        divider(b, s, 16)
        self._graph(b, "root")
        divider(b, s, 16)
        self.caps(b, "Özet")
        grid = tk.Frame(b, bg=C["surface"])
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        for i, (k, label) in enumerate((("apps", "Aktif uygulama"), ("rules", "Kural"),
                                        ("dropped", "Sınırda düşürülen paket"), ("blocked", "Engellenen paket"))):
            self.label(grid, label, F.small, C["muted"]).grid(row=i, column=0, sticky="w", pady=2)
            v = self.label(grid, "", F.smallb)
            v.grid(row=i, column=1, sticky="e", pady=2)
            self.live[k] = v
        self.label(b, "Ayrıntı ve kurallar için listeden bir uygulama seçin.\nSağ tık hızlı işlemler menüsünü açar.",
                   F.tiny, C["faint"], justify="left").pack(anchor="w", side="bottom")

    def _detail_app(self, name):
        s, F = self.s, self.F
        b = self._body()
        top = tk.Frame(b, bg=C["surface"])
        top.pack(fill="x")
        tk.Label(top, image=self._icon(name, self.big_px, self.big_icons), bg=C["surface"]).pack(side="left",
                                                                                                anchor="n")
        tt = tk.Frame(top, bg=C["surface"])
        tt.pack(side="left", padx=int(14 * s), fill="x", expand=True)
        self.label(tt, fit(self.app_desc(name), F.h2, int(280 * s)), F.h2).pack(anchor="w")
        self.label(tt, fit_middle(self.app_path(name) or name, F.tiny, int(280 * s)), F.tiny,
                   C["muted"]).pack(anchor="w")
        st = self.label(tt, "", F.tiny)
        st.pack(anchor="w", pady=(int(4 * s), 0))
        self.live["state"] = st

        if name != UNKNOWN:
            r = self.rules.get(name) or new_rule()
            divider(b, s, 16)
            self.caps(b, "Hız sınırı")
            self._limit_row(b, name, "down", r)
            self._limit_row(b, name, "up", r)
            divider(b, s, 14)
            self.caps(b, "Erişim")
            for key, label in (("block_in", "Gelen trafiği engelle"), ("block_out", "Giden trafiği engelle")):
                row = tk.Frame(b, bg=C["surface"])
                row.pack(fill="x", pady=int(4 * s))
                self.label(row, label).pack(side="left")
                Switch(row, s, r[key], lambda v, k=key: self.update_rule(name, **{k: v}),
                       color=C["block"]).pack(side="right")
        divider(b, s, 14)
        self._graph(b, name)

        if name != UNKNOWN:
            acts = tk.Frame(b, bg=C["surface"])
            acts.pack(side="bottom", fill="x", pady=(int(12 * s), 0))
            Button(acts, self, "Bağlantıları kes", lambda: self.kill_connections(name), icon="cut",
                   kind="danger").pack(side="left")
            Button(acts, self, "Konum", lambda: self.open_location(name), icon="folder").pack(side="left",
                                                                                            padx=int(6 * s))
            Button(acts, self, "Sıfırla", lambda: self.reset_rules(name), icon="reset").pack(side="left")

        divider(b, s, 14)
        ch = tk.Frame(b, bg=C["surface"])
        ch.pack(fill="x", pady=(0, int(4 * s)))
        self.label(ch, "BAĞLANTILAR", F.caps, C["muted"]).pack(side="left")
        cnt = self.label(ch, "", F.tiny, C["muted"])
        cnt.pack(side="right")
        self.live["conn_count"] = cnt
        tf = tk.Frame(b, bg=C["surface"])
        tf.pack(fill="both", expand=True)
        tv = ttk.Treeview(tf, columns=("dir", "down", "up"), style="Conn.Treeview", selectmode="browse",
                          show="tree")
        tv.column("#0", width=int(150 * s), minwidth=int(110 * s), stretch=True)
        tv.column("dir", width=int(62 * s), stretch=False)
        tv.column("down", width=int(74 * s), anchor="e", stretch=False)
        tv.column("up", width=int(70 * s), anchor="e", stretch=False)
        sb = ttk.Scrollbar(tf, orient="vertical", command=tv.yview, style="Dark.Vertical.TScrollbar")
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tv.tag_configure("idle", foreground=C["faint"])
        tv.tag_configure("odd", background=mix(C["surface2"], C["surface"], 0.4))
        tv.bind("<Button-3>", lambda e: self._conn_menu(tv, e))
        self.live["conns"] = (tv, name)

    def _limit_row(self, parent, name, which, r):
        s, F = self.s, self.F
        color = C["down"] if which == "down" else C["up"]
        top = tk.Frame(parent, bg=C["surface"])
        top.pack(fill="x", pady=(int(2 * s), 0))
        self.label(top, "●", F.tiny, color).pack(side="left")
        self.label(top, "İndirme" if which == "down" else "Yükleme").pack(side="left", padx=(int(6 * s), 0))
        sw = Switch(top, s, r[f"{which}_on"], color=C["limit"])
        sw.pack(side="right")
        val = self.label(top, "", F.smallb, cursor="xterm")
        val.pack(side="right", padx=int(10 * s))
        row = tk.Frame(parent, bg=C["surface"])
        row.pack(fill="x", pady=(int(2 * s), int(6 * s)))
        state = {"rate": r[which] or MB}
        slider = Slider(row, self, state["rate"], C["limit"], None, None)
        slider.pack(fill="x")

        def show():
            on = sw.value
            val.configure(text=fmt_limit(state["rate"]) if on else "Sınırsız", fg=C["text"] if on else C["muted"])
            slider.active = on
            slider.redraw()

        def commit():
            self.update_rule(name, **{which: state["rate"], f"{which}_on": sw.value})
            show()

        def move(v):
            state["rate"] = v
            if not sw.value:
                sw.set(True)
            show()

        def edit(_e=None):
            var = tk.StringVar(value=fmt_limit(state["rate"]).replace("/s", "") if sw.value else "")
            ent = self.entry(top, var, width=9)
            val.pack_forget()
            ent.pack(side="right", padx=int(10 * s), before=sw)
            ent.focus_set()
            ent.select_range(0, "end")
            done = {"v": False}

            def finish(apply_):
                if done["v"]:
                    return
                done["v"] = True
                if apply_:
                    try:
                        v = parse_human(var.get())
                    except ValueError:
                        self.root.bell()
                        v = None
                    if v is not None:
                        if v > 0:
                            state["rate"] = v
                            slider.set_value(v)
                        sw.set(v > 0)
                ent.destroy()
                val.pack(side="right", padx=int(10 * s), before=sw)
                commit()

            ent.bind("<Return>", lambda _e: finish(True))
            ent.bind("<FocusOut>", lambda _e: finish(True))
            ent.bind("<Escape>", lambda _e: finish(False))

        slider.on_move, slider.on_commit = move, lambda _v: commit()
        sw.command = lambda _v: commit()
        val.bind("<Button-1>", edit)
        show()

    def _conn_menu(self, tv, e):
        iid = tv.identify_row(e.y)
        if not iid:
            return
        tv.selection_set(iid)
        proto, port = map(int, iid.split("|"))
        f = self.conns.flows.get((proto, port))
        if not (f and proto == 6 and f[2]):
            return
        m = self.menu
        m.delete(0, "end")
        m.add_command(label="   Bu bağlantıyı kes   ",
                      command=lambda: (kill_tcp(f[1], port, f[2], f[3]), self.conns._kick.set(),
                                       self.toast_msg("Bağlantı kesildi")))
        m.tk_popup(e.x_root, e.y_root)

    def update_detail(self):
        L = self.live
        if not L:
            return
        fmt = lambda v: fmt_rate(v, self.unit)
        try:
            if "net_inet" in L:
                for k, idx in (("inet", 0), ("local", 1)):
                    d, u = self.rate_net[idx]
                    L[f"net_{k}"].configure(text=f"↓ {fmt(d)}    ↑ {fmt(u)}")
                L["apps"].configure(text=str(len(self.conns.by_name)))
                L["rules"].configure(text=str(len(self.rules)))
                L["dropped"].configure(text=str(self.engine.shaper.dropped))
                L["blocked"].configure(text=str(self.engine.blocked))
            key = "root" if self.sel is None else self.sel
            d, u = self.total_rate() if self.sel is None else self.rate_app.get(self.sel, (0, 0))
            if "g_down" in L:
                L["g_down"].configure(text=f"↓ {fmt(d)}")
                L["g_up"].configure(text=f"↑ {fmt(u)}")
            if "state" in L:
                t = self.tot[key]
                n = len(self.conns.by_name.get(self.sel, []))
                tot = f"   ·   ↓ {fmt_size(t[0])}  ↑ {fmt_size(t[1])}"
                L["state"].configure(text=(f"●  Çevrimiçi" if n else "●  Çevrimdışı") + tot,
                                     fg=C["ok"] if n else C["faint"])
            if "conns" in L:
                self._update_conns(*L["conns"])
            if "graph" in L:
                self.draw_graph(*L["graph"])
        except tk.TclError:
            pass

    def _update_conns(self, tv, name):
        fmt = lambda v: fmt_rate(v, self.unit)
        have = set(tv.get_children())
        want = []
        for proto, port in self.conns.by_name.get(name, []):
            f = self.conns.flows.get((proto, port))
            d, u = self.rate_flow.get((proto, port), (0, 0))
            want.append((d + u, proto, port, f, d, u))
        want.sort(key=lambda x: -x[0])
        keep = set()
        states = {"ESTABLISHED": "açık", "TIME_WAIT": "kapanıyor", "CLOSE_WAIT": "kapanıyor", "LISTEN": "dinliyor",
                  "SYN_SENT": "bağlanıyor"}
        for idx, (_, proto, port, f, d, u) in enumerate(want):
            iid = f"{proto}|{port}"
            keep.add(iid)
            pn = "TCP" if proto == 6 else "UDP"
            text = f"{pn}  {f[2]}:{f[3]}" if f and f[2] else f"{pn}  :{port}"
            state = states.get(f[4], (f[4] or "—").lower()) if f else ""
            vals = (state, fmt(d) if d >= 1 else "", fmt(u) if u >= 1 else "")
            tags = (("idle",) if d + u < 1 else ()) + (("odd",) if idx % 2 else ())
            if iid in have:
                tv.item(iid, text=text, values=vals, tags=tags)
            else:
                tv.insert("", "end", iid=iid, text=text, values=vals, tags=tags)
            if tv.index(iid) != idx:
                tv.move(iid, "", idx)
        for iid in have - keep:
            tv.delete(iid)
        if "conn_count" in self.live:
            self.live["conn_count"].configure(text=f"{len(want)} adet")

    def draw_graph(self, cv, key):
        try:
            cv.delete("all")
            W, H = cv.winfo_width(), cv.winfo_height()
        except tk.TclError:
            return
        if W < 60:
            return
        s, F = self.s, self.F
        data = list(self.hist.get(key, ()))
        T, B = 4 * s, 16 * s
        ph, pw = H - T - B, W
        peak = max([max(a, b) for a, b in data] or [0])
        top = 1024.0
        while top < peak * 1.15:
            top *= 2
        for i in (1, 2):
            y = T + ph - ph * i / 2
            cv.create_line(0, y, pw, y, fill=C["line"], dash=(1, 4))
        cv.create_text(0, T + 6 * s, text=fmt_rate(top, self.unit), font=F.tiny, fill=C["faint"], anchor="w")
        cv.create_line(0, T + ph, pw, T + ph, fill=C["line"])
        for m_, anchor in ((10, "w"), (5, "center"), (0, "e")):
            x = pw - pw * (m_ * 60) / (HIST - 1)
            cv.create_text(x, H - 5 * s, text="şimdi" if m_ == 0 else f"−{m_} dk", font=F.tiny, fill=C["faint"],
                           anchor=anchor)
        if len(data) < 2:
            return
        step = pw / (HIST - 1)
        x0 = pw - (len(data) - 1) * step
        for idx, col in ((1, C["up"]), (0, C["down"])):
            pts = [(x0 + i * step, T + ph - ph * min(p[idx] / top, 1.0)) for i, p in enumerate(data)]
            flat = [c for p in pts for c in p]
            cv.create_polygon([x0, T + ph] + flat + [pts[-1][0], T + ph], fill=mix(col, C["surface"], 0.88),
                              outline="")
            cv.create_line(flat, fill=col, width=max(1, 1.4 * s))

    def on_close(self):
        self.save()
        self.conns.running = False
        self.engine.stop()
        self.root.destroy()


def main():
    if sys.platform != "win32":
        print("Bu program yalnızca Windows'ta çalışır.")
        sys.exit(1)
    if not is_admin():
        if not relaunch_as_admin():
            fatal("Bu program yönetici yetkisi gerektirir.")
        sys.exit(0)
    for fn in (lambda: ctypes.windll.winmm.timeBeginPeriod(1),
               lambda: ctypes.windll.shcore.SetProcessDpiAwareness(1),
               lambda: ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Mimas.MimasLimitter")):
        try:
            fn()
        except Exception:
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
