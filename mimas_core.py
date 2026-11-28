"""
MimasLimitter çekirdeği: paket yakalama, hız şekillendirme, engelleme,
port -> uygulama eşlemesi, ayarlar ve Win32 yardımcıları.
"""

import collections
import ctypes
import json
import os
import socket
import struct
import threading
import time
from ctypes import wintypes

import psutil
import pydivert
from PIL import Image

APP_NAME = "MimasLimitter"
APP_VERSION = "2.1.0"
_APPDATA = os.environ.get("APPDATA", os.path.expanduser("~"))
CONFIG_DIR = os.path.join(_APPDATA, APP_NAME)
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
LEGACY_CONFIG = os.path.join(_APPDATA, "PyNetLimiter", "config.json")

PRIMARY_FILTER = "(tcp or udp) and !loopback"
FALLBACK_FILTER = "tcp or udp"
UNKNOWN = "(bilinmeyen)"
UNITS = ["otobayt", "otobit", "KB/s", "MB/s"]


# --------------------------------------------------------------------------
# Biçimlendirme
# --------------------------------------------------------------------------
def _tr(s):
    return s.replace(".", ",")


def fmt_rate(bps, unit="otobayt"):
    if unit == "KB/s":
        return _tr(f"{bps / 1024:.1f} KB/s")
    if unit == "MB/s":
        return _tr(f"{bps / 1048576:.2f} MB/s")
    if unit == "otobit":
        b = bps * 8
        for u, d in (("Gbit/s", 1e9), ("Mbit/s", 1e6), ("Kbit/s", 1e3)):
            if b >= d:
                return _tr(f"{b / d:.2f} {u}")
        return f"{b:.0f} bit/s"
    for u, d in (("GB/s", 1 << 30), ("MB/s", 1 << 20), ("KB/s", 1 << 10)):
        if bps >= d:
            return _tr(f"{bps / d:.2f} {u}")
    return f"{bps:.0f} B/s"


def fmt_size(n):
    for u, d in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= d:
            return _tr(f"{n / d:.2f} {u}")
    return f"{n:.0f} B"


def fmt_limit(bps):
    if not bps:
        return "—"
    kb = bps / 1024
    return _tr(f"{kb / 1024:g} MB/s") if kb >= 1024 and bps % 1048576 == 0 else _tr(f"{kb:g} KB/s")


def unit_of(bps):
    return "MB/s" if bps and bps % 1048576 == 0 else "KB/s"


def val_in_unit(bps):
    if not bps:
        return ""
    return _tr(f"{bps / (1048576 if unit_of(bps) == 'MB/s' else 1024):g}")


def parse_rate(text, unit):
    text = text.strip().replace(",", ".")
    if not text:
        return 0
    v = float(text)
    if v < 0:
        raise ValueError
    return int(v * (1048576 if unit == "MB/s" else 1024))


# --------------------------------------------------------------------------
# Ayarlar / kurallar
# --------------------------------------------------------------------------
def new_rule():
    return {"down": 0, "up": 0, "down_on": False, "up_on": False,
            "block_in": False, "block_out": False, "path": "", "desc": ""}


def rule_empty(r):
    return not (r["down_on"] or r["up_on"] or r["block_in"] or r["block_out"] or r["down"] or r["up"])


def load_config():
    cfg = {"rules": {}, "limiter": True, "blocker": True, "unit": "otobayt", "geometry": "", "theme": "gece", "density": "rahat"}
    data = None
    for path in (CONFIG_PATH, LEGACY_CONFIG):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            break
        except Exception:
            continue
    if data is None:
        return cfg
    for k, v in data.get("rules", {}).items():
        r = new_rule()
        r.update({kk: v[kk] for kk in r if kk in v})
        cfg["rules"][k.lower()] = r
    for k, v in data.get("limits", {}).items():          # v1.0 biçimi
        r = new_rule()
        r["down"], r["up"] = int(v[0]), int(v[1])
        r["down_on"], r["up_on"] = r["down"] > 0, r["up"] > 0
        cfg["rules"].setdefault(k.lower(), r)
    cfg["limiter"] = bool(data.get("limiter", data.get("enabled", True)))
    cfg["blocker"] = bool(data.get("blocker", True))
    cfg["unit"] = data.get("unit", "otobayt") if data.get("unit") in UNITS else "otobayt"
    cfg["geometry"] = data.get("geometry", "") if os.path.exists(CONFIG_PATH) else ""
    cfg["theme"] = data.get("theme", "gece")
    cfg["density"] = data.get("density", "rahat")
    return cfg


def save_config(cfg):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        os.replace(tmp, CONFIG_PATH)
    except Exception as e:
        print("Ayarlar kaydedilemedi:", e)


# --------------------------------------------------------------------------
# Win32 yardımcıları: simge, dosya açıklaması, bağlantı kesme, koyu başlık
# --------------------------------------------------------------------------
class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


class MIB_TCPROW(ctypes.Structure):
    _fields_ = [("dwState", wintypes.DWORD), ("dwLocalAddr", wintypes.DWORD),
                ("dwLocalPort", wintypes.DWORD), ("dwRemoteAddr", wintypes.DWORD),
                ("dwRemotePort", wintypes.DWORD)]


_W = {}


def _win():
    if _W:
        return _W
    u, g, v = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.version
    VP = ctypes.c_void_p
    u.PrivateExtractIconsW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       ctypes.POINTER(VP), ctypes.POINTER(wintypes.UINT),
                                       wintypes.UINT, wintypes.UINT]
    u.PrivateExtractIconsW.restype = wintypes.UINT
    u.DrawIconEx.argtypes = [VP, ctypes.c_int, ctypes.c_int, VP, ctypes.c_int, ctypes.c_int,
                             wintypes.UINT, VP, wintypes.UINT]
    u.DestroyIcon.argtypes = [VP]
    g.CreateCompatibleDC.argtypes = [VP]
    g.CreateCompatibleDC.restype = VP
    g.CreateDIBSection.argtypes = [VP, VP, wintypes.UINT, ctypes.POINTER(VP), VP, wintypes.DWORD]
    g.CreateDIBSection.restype = VP
    g.SelectObject.argtypes = [VP, VP]
    g.SelectObject.restype = VP
    g.DeleteObject.argtypes = [VP]
    g.DeleteDC.argtypes = [VP]
    v.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, VP]
    v.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, VP]
    v.VerQueryValueW.argtypes = [VP, wintypes.LPCWSTR, ctypes.POINTER(VP), ctypes.POINTER(wintypes.UINT)]
    _W.update(u=u, g=g, v=v)
    return _W


def exe_icon(path, size):
    """exe dosyasının simgesini PIL Image olarak döndürür."""
    if not path or not os.path.exists(path):
        return None
    w = _win()
    u, g = w["u"], w["g"]
    hicon = ctypes.c_void_p()
    try:
        n = u.PrivateExtractIconsW(path, 0, size, size, ctypes.byref(hicon), None, 1, 0)
    except Exception:
        return None
    if n in (0, 0xFFFFFFFF) or not hicon.value:
        return None
    data = None
    try:
        hdc = g.CreateCompatibleDC(None)
        bmi = BITMAPINFOHEADER(40, size, -size, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        hbmp = g.CreateDIBSection(hdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        if hbmp and bits.value:
            old = g.SelectObject(hdc, hbmp)
            u.DrawIconEx(hdc, 0, 0, hicon, size, size, 0, None, 3)
            data = ctypes.string_at(bits.value, size * size * 4)
            g.SelectObject(hdc, old)
            g.DeleteObject(hbmp)
        g.DeleteDC(hdc)
    finally:
        u.DestroyIcon(hicon)
    if not data:
        return None
    img = Image.frombuffer("RGBA", (size, size), data, "raw", "BGRA", 0, 1).copy()
    if img.getchannel("A").getextrema()[1] == 0:
        img.putalpha(255)
    return img


def file_description(path):
    if not path or not os.path.exists(path):
        return ""
    try:
        v = _win()["v"]
        size = v.GetFileVersionInfoSizeW(path, None)
        if not size:
            return ""
        buf = ctypes.create_string_buffer(size)
        if not v.GetFileVersionInfoW(path, 0, size, buf):
            return ""
        lp, ln = ctypes.c_void_p(), wintypes.UINT()
        langs = []
        if v.VerQueryValueW(buf, r"\VarFileInfo\Translation", ctypes.byref(lp), ctypes.byref(ln)) and ln.value >= 4:
            arr = (ctypes.c_ushort * (ln.value // 2)).from_address(lp.value)
            langs = [(arr[i], arr[i + 1]) for i in range(0, len(arr) - 1, 2)]
        for lang, cp in langs + [(0x0409, 0x04B0), (0x0409, 0x04E4), (0x041F, 0x04B0)]:
            key = f"\\StringFileInfo\\{lang:04x}{cp:04x}\\FileDescription"
            if v.VerQueryValueW(buf, key, ctypes.byref(lp), ctypes.byref(ln)) and ln.value > 1:
                s = ctypes.wstring_at(lp.value, ln.value).split("\x00")[0].strip()
                if s:
                    return s
    except Exception:
        pass
    return ""


def kill_tcp(laddr, lport, raddr, rport):
    """IPv4 TCP bağlantısını sonlandırır (yönetici gerekir)."""
    try:
        la = struct.unpack("<I", socket.inet_aton(laddr))[0]
        ra = struct.unpack("<I", socket.inet_aton(raddr))[0]
    except OSError:
        return False
    row = MIB_TCPROW(12, la, socket.htons(lport), ra, socket.htons(rport))
    try:
        return ctypes.windll.iphlpapi.SetTcpEntry(ctypes.byref(row)) == 0
    except Exception:
        return False


def dark_titlebar(win, dark=True):
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        val = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), 4) == 0:
                break
        # SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER: başlık çubuğunu hemen yeniden çiz
        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0020 | 0x0002 | 0x0001 | 0x0004)
    except Exception:
        pass


# --------------------------------------------------------------------------
# Port -> uygulama eşlemesi
# --------------------------------------------------------------------------
class ConnTable:
    def __init__(self):
        self.port_map = {}       # (proto, port) -> exe adı
        self.flows = {}          # (proto, port) -> (ad, yerel ip, uzak ip, uzak port, durum)
        self.by_name = {}        # ad -> [(proto, port)]
        self.pids_by_name = {}
        self.exe_by_name = {}
        self._pcache = {}        # pid -> (ad, exe)
        self._kick = threading.Event()
        self.running = True

    def lookup(self, proto, port):
        name = self.port_map.get((proto, port))
        if name is None:
            self._kick.set()
        return name

    def run(self):
        while self.running:
            self.refresh()
            self._kick.wait(1.0)
            self._kick.clear()
            time.sleep(0.15)

    def _proc(self, pid, cache):
        info = cache.get(pid) or self._pcache.get(pid)
        if info is None:
            try:
                p = psutil.Process(pid)
                name = p.name().lower()
                try:
                    exe = p.exe()
                except Exception:
                    exe = ""
                info = (name, exe)
            except Exception:
                info = (f"pid {pid}", "")
        cache[pid] = info
        return info

    def refresh(self):
        try:
            conns = psutil.net_connections(kind="inet")
        except Exception:
            return
        port_map, flows, pids, exes, cache = {}, {}, {}, {}, {}
        for c in conns:
            if not c.laddr or not c.pid:
                continue
            name, exe = self._proc(c.pid, cache)
            proto = 6 if c.type == socket.SOCK_STREAM else 17
            key = (proto, c.laddr.port)
            port_map[key] = name
            old = flows.get(key)
            if old is None or (not old[2] and c.raddr):
                flows[key] = (name, c.laddr.ip, c.raddr.ip if c.raddr else "",
                              c.raddr.port if c.raddr else 0, c.status if proto == 6 else "")
            pids.setdefault(name, set()).add(c.pid)
            if exe:
                exes[name] = exe
        by_name = {}
        for key, f in flows.items():
            by_name.setdefault(f[0], []).append(key)
        self._pcache = cache
        self.port_map, self.flows, self.by_name = port_map, flows, by_name
        self.pids_by_name = pids
        self.exe_by_name.update(exes)


# --------------------------------------------------------------------------
# İstatistik
# --------------------------------------------------------------------------
class Stats:
    def __init__(self):
        self.lock = threading.Lock()
        self._reset()
        self.t0 = time.perf_counter()

    def _reset(self):
        self.app = collections.defaultdict(lambda: [0, 0])
        self.flow = collections.defaultdict(lambda: [0, 0])
        self.net = [[0, 0], [0, 0]]          # [internet, yerel] x [in, out]

    def add(self, name, flow, local, inbound, size):
        i = 0 if inbound else 1
        with self.lock:
            self.app[name][i] += size
            self.flow[flow][i] += size
            self.net[1 if local else 0][i] += size

    def snapshot(self):
        with self.lock:
            app, flow, net = self.app, self.flow, self.net
            self._reset()
            now = time.perf_counter()
            dt, self.t0 = max(now - self.t0, 1e-3), now
        return dt, app, flow, net


def parse_packet(raw, inbound):
    """(proto, yerel port, yerel ağ mı) döndürür; tanınmazsa proto=None."""
    v = raw[0] >> 4
    if v == 4:
        off = (raw[0] & 15) * 4
        proto = raw[9]
        a = 12 if inbound else 16
        b0, b1 = raw[a], raw[a + 1]
        local = (b0 == 10 or b0 == 127 or b0 >= 224 or (b0 == 172 and 16 <= b1 <= 31)
                 or (b0 == 192 and b1 == 168) or (b0 == 169 and b1 == 254))
    elif v == 6:
        off = 40
        proto = raw[6]
        a = 8 if inbound else 24
        b0, b1 = raw[a], raw[a + 1]
        local = (b0 == 0xFE and (b1 & 0xC0) == 0x80) or (b0 & 0xFE) == 0xFC or b0 == 0xFF
    else:
        return None, 0, False
    if proto not in (6, 17) or len(raw) < off + 4:
        return None, 0, False
    p = off + (2 if inbound else 0)
    return proto, (raw[p] << 8) | raw[p + 1], local


# --------------------------------------------------------------------------
# Hız şekillendirici (token bucket + kuyruk)
# --------------------------------------------------------------------------
class Bucket:
    __slots__ = ("rate", "tokens", "last", "q", "qbytes")

    def __init__(self, rate):
        self.rate = rate
        self.tokens = self.burst()
        self.last = time.perf_counter()
        self.q = collections.deque()
        self.qbytes = 0

    def burst(self):
        return max(self.rate * 0.05, 3000)

    def max_queue(self):
        return max(self.rate * 0.3, 32 * 1514)

    def refill(self, now):
        self.tokens = min(self.burst(), self.tokens + (now - self.last) * self.rate)
        self.last = now


class Shaper:
    def __init__(self, sender):
        self.sender = sender
        self.lock = threading.Lock()
        self.buckets = {}
        self.dropped = 0
        self.running = True

    def submit(self, key, rate, pkt, size):
        with self.lock:
            b = self.buckets.get(key)
            if b is None:
                b = self.buckets[key] = Bucket(rate)
            elif b.rate != rate:
                b.rate = rate
            b.refill(time.perf_counter())
            if not b.q and b.tokens >= 0:
                b.tokens -= size
                return True
            if b.qbytes + size > b.max_queue():
                self.dropped += 1
                return False
            b.q.append((pkt, size))
            b.qbytes += size
            return False

    def sync(self, active_keys):
        out = []
        with self.lock:
            for key in list(self.buckets):
                if key not in active_keys:
                    out.extend(p for p, _ in self.buckets.pop(key).q)
        for p in out:
            self.sender(p)

    def flush_all(self):
        self.sync(set())

    def run(self):
        while self.running:
            out = []
            with self.lock:
                now = time.perf_counter()
                for b in self.buckets.values():
                    if not b.q:
                        continue
                    b.refill(now)
                    while b.q and b.tokens >= 0:
                        pkt, size = b.q.popleft()
                        b.qbytes -= size
                        b.tokens -= size
                        out.append(pkt)
            for p in out:
                self.sender(p)
            time.sleep(0.001)


# --------------------------------------------------------------------------
# Paket motoru
# --------------------------------------------------------------------------
class Engine:
    def __init__(self, conns, stats):
        self.conns = conns
        self.stats = stats
        self.rules = {}       # ad -> (down Bps, up Bps, block_in, block_out)
        self.running = False
        self.blocked = 0
        self.w = None
        self.send_lock = threading.Lock()
        self.shaper = Shaper(self._send)

    def start(self):
        last_err = None
        for flt in (PRIMARY_FILTER, FALLBACK_FILTER):
            try:
                w = pydivert.WinDivert(flt)
                w.open()
                self.w = w
                break
            except Exception as e:
                last_err = e
        if self.w is None:
            raise RuntimeError(f"WinDivert açılamadı: {last_err}")
        try:
            self.w.set_param(pydivert.Param.QUEUE_LEN, 8192)
            self.w.set_param(pydivert.Param.QUEUE_TIME, 2000)
        except Exception:
            pass
        self.running = True
        threading.Thread(target=self._recv_loop, daemon=True).start()
        threading.Thread(target=self.shaper.run, daemon=True).start()

    def stop(self):
        self.running = False
        self.shaper.running = False
        try:
            self.shaper.flush_all()
        except Exception:
            pass
        if self.w is not None:
            try:
                self.w.close()
            except Exception:
                pass

    def set_rules(self, rules):
        self.rules = dict(rules)
        active = set()
        for name, (down, up, _bi, _bo) in self.rules.items():
            if down:
                active.add((name, True))
            if up:
                active.add((name, False))
        self.shaper.sync(active)

    def _send(self, pkt):
        try:
            with self.send_lock:
                self.w.send(pkt)
        except Exception:
            pass

    def _recv_loop(self):
        w, conns, stats, shaper = self.w, self.conns, self.stats, self.shaper
        while self.running:
            try:
                pkt = w.recv()
            except Exception:
                if not self.running:
                    break
                continue
            try:
                raw = pkt.raw
                inbound = pkt.is_inbound
                size = len(raw)
                proto, lport, local = parse_packet(raw, inbound)
                if proto is None:
                    proto = 6 if pkt.tcp is not None else 17
                    lport = pkt.dst_port if inbound else pkt.src_port
                name = conns.lookup(proto, lport)
                stats.add(name or UNKNOWN, (proto, lport), local, inbound, size)
                if name:
                    r = self.rules.get(name)
                    if r:
                        if r[2] if inbound else r[3]:
                            self.blocked += 1
                            continue
                        rate = r[0] if inbound else r[1]
                        if rate > 0 and not shaper.submit((name, inbound), rate, pkt, size):
                            continue
            except Exception:
                pass
            self._send(pkt)


