"""Hand-drawn whiteboard renderer (Pillow + numpy + ffmpeg).

FIDELITY NOTE - this renderer exists to be (nearly) IDENTICAL in look and feel to the 'Caleb Writes Code' videos:
pure-black canvas, monoline marker strokes *written live on the spoken word* (text too: see cm_hand.py), one accumulating
diagram per chapter, a CAMERA THAT MOVES like the reference (default view fits the canvas; scene `camera` keyframes add push-ins, pans and
zoom-outs, timed to the narration), some elements SPAWN in instantly (`"draw":"spawn"`) instead of being hand-drawn, hard cuts only (one black frame between chapters), white evidence
cutaways with chunky red #FD2424 pointer arrows, nothing else.  Do not add effects (fades, shadows, gradients, glow,
easing on arrows, music/SFX).  `cm.py audit` checks the finished project against the measured reference numbers.

SELF-CONTAINED: no system fonts, no OS-specific tools.  Text is drawn with our own bundled single-stroke font (cm_hand.py),
shapes are procedural, output goes through ffmpeg.  Works the same on Windows / macOS / Linux.

World coordinates = a 1920x1080 page.  Output size is independent (default 1280x720).
"""
import math, os, random, subprocess, sys, zlib
from multiprocessing import Pool
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

import cm_hand
from cm_common import find_ffmpeg, load_json

BASE_W, BASE_H = 1920, 1080

PALETTE = {
    "white": (255, 255, 255), "yellow": (236, 245, 110), "green": (110, 251, 123), "magenta": (243, 109, 234),
    "blue": (109, 120, 236), "sky": (96, 145, 220), "coral": (241, 108, 110), "orange": (255, 173, 42),
    "red": (253, 36, 36), "gray": (150, 150, 150), "cyan": (110, 220, 240),
}
POINTER_RED = (253, 36, 36)
LINE_W = 5.0
SPEED = 900.0   # stroke draw speed, world px / s
CPS = 13.0      # handwriting characters / s

_font_cache = {}


def get_font(px, ui=False):
    """Only used for debug labels / missing-asset placeholders: Pillow's bundled font (no system fonts)."""
    key = int(round(max(px, 6)))
    if key not in _font_cache:
        _font_cache[key] = ImageFont.load_default(size=key)
    return _font_cache[key]


def color_of(c, default="white"):
    if c is None:
        c = default
    if isinstance(c, (list, tuple)):
        return tuple(int(v) for v in c[:3])
    if isinstance(c, str):
        if c.startswith("#") and len(c) == 7:
            return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        return PALETTE.get(c.lower(), PALETTE[default])
    return PALETTE[default]


# ------------------------------------------------------------------ geometry
def resample(pts, step=6.0):
    pts = np.asarray(pts, float)
    if len(pts) < 2:
        return pts
    seg = np.hypot(*np.diff(pts, axis=0).T)
    cum = np.r_[0, np.cumsum(seg)]
    L = cum[-1]
    if L < 1e-6:
        return pts[:1]
    n = max(2, int(L / step) + 1)
    s = np.linspace(0, L, n)
    return np.c_[np.interp(s, cum, pts[:, 0]), np.interp(s, cum, pts[:, 1])]


def wobble(pts, seed, amp=1.5):
    p = resample(pts, 6.0)
    if len(p) < 3:
        return p
    d = np.gradient(p, axis=0)
    nrm = np.c_[-d[:, 1], d[:, 0]]
    nl = np.hypot(nrm[:, 0], nrm[:, 1])
    nl[nl == 0] = 1
    nrm = nrm / nl[:, None]
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    rng = random.Random(seed)
    f1, f2 = rng.uniform(.012, .028), rng.uniform(.04, .08)
    off = amp * (np.sin(s * f1 + rng.uniform(0, 6.28)) + 0.45 * np.sin(s * f2 + rng.uniform(0, 6.28)))
    return p + nrm * off[:, None]


def catmull(pts, n=12):
    P = np.asarray(pts, float)
    if len(P) < 3:
        return P
    P = np.vstack([P[0], P, P[-1]])
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for t in np.linspace(0, 1, n, endpoint=False):
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(P[-2])
    return np.array(out)


def bend_path(a, b, bend=0.0):
    a, b = np.array(a, float), np.array(b, float)
    if abs(bend) < 1e-3:
        return np.array([a, b])
    mid = (a + b) / 2
    d = b - a
    nrm = np.array([-d[1], d[0]])
    nl = np.hypot(*nrm) or 1
    ctrl = mid + nrm / nl * bend * np.hypot(*d) * 0.5
    t = np.linspace(0, 1, 24)[:, None]
    return (1 - t) ** 2 * a + 2 * (1 - t) * t * ctrl + t ** 2 * b


def poly_len(p):
    return float(np.hypot(*np.diff(p, axis=0).T).sum()) if len(p) > 1 else 0.0


def stroke_part(pts, color, width=LINE_W, seed=0, amp=1.4, speed=SPEED):
    p = wobble(pts, seed, amp) if len(pts) > 1 else np.asarray(pts, float)
    L = poly_len(p)
    return {"k": "stroke", "pts": p, "w": width, "c": color, "cost": max(L / speed, 0.06)}


def arrow_head(path, size=30.0, spread=0.48):
    path = np.asarray(path, float)
    tip = path[-1]
    back = path[::-1]
    k = 1
    while k < len(back) - 1 and np.hypot(*(back[k] - tip)) < 14:
        k += 1
    v = back[k] - tip
    n = np.hypot(*v) or 1
    v = v / n
    out = []
    for s in (spread, -spread):
        c, sn = math.cos(s), math.sin(s)
        r = np.array([v[0] * c - v[1] * sn, v[0] * sn + v[1] * c])
        out.append(np.array([tip, tip + r * size]))
    return out


def dashed(p, dash=20.0, gap=14.0):
    p = resample(p, 4.0)
    seg = np.hypot(*np.diff(p, axis=0).T)
    cum = np.r_[0, np.cumsum(seg)]
    out, s = [], 0.0
    while s < cum[-1]:
        e = min(s + dash, cum[-1])
        m = (cum >= s) & (cum <= e)
        if m.sum() >= 2:
            out.append(p[m])
        s += dash + gap
    return out


def bbox_of(pts):
    pts = np.asarray(pts, float).reshape(-1, 2)
    return [pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max()]


def union(bbs):
    bbs = [b for b in bbs if b]
    if not bbs:
        return None
    return [min(b[0] for b in bbs), min(b[1] for b in bbs), max(b[2] for b in bbs), max(b[3] for b in bbs)]


def text_metrics(s, size):
    return cm_hand.measure(s, size)


# ------------------------------------------------------------------ elements
class El:
    def __init__(self, spec, idx, epoch, scene_idx):
        self.spec = spec
        self.id = spec.get("id") or "e%d" % idx
        self.idx = idx
        self.epoch = epoch
        self.scene = scene_idx
        self.type = spec.get("type", "text")
        self.parts = []
        self.bbox = None
        self.t = None
        self.t_remove = None
        self.z = spec.get("z", 100 if self.type == "pointer" else 0)
        self.hold = None
        self.view = self.type not in ("pointer", "cutaway")
        self.dur = 0.0
        self.seed = zlib.crc32(self.id.encode()) & 0xffff

    def finalize(self):
        cost = sum(p["cost"] for p in self.parts)
        speed = float(self.spec.get("speed", 1.0))
        self.cost = cost
        self.dur = cost / speed if cost > 0 else 0.0
        if self.type == "pointer":
            self.hold = float(self.spec.get("hold", 1.4))
        if self.spec.get("draw") == "spawn":   # instant spawn: fully there on its cue, no stroke animation
            self.dur = 0.0


def _color(spec, default):
    return color_of(spec.get("color"), default)


def build_text_parts(s, x, y, size, color, anchor, seed=0, bold=False):
    """Text = real pen strokes from our own font (cm_hand), replayed in writing order at ~13 chars/s."""
    strokes, bb, pw, nchars = cm_hand.write(s, x, y, size, anchor, seed, bold)
    total_len = sum(poly_len(p) for p in strokes) or 1.0
    total_time = max(nchars / CPS, 0.12)
    parts = []
    for p in strokes:
        cost = total_time * (0.8 * poly_len(p) / total_len + 0.2 / max(len(strokes), 1))
        parts.append({"k": "stroke", "pts": p, "w": pw, "c": color, "cost": max(cost, 0.012)})
    return parts, bb


def build_element(spec, idx, epoch, scene_idx, assets, warn):
    e = El(spec, idx, epoch, scene_idx)
    t = e.type
    seed = e.seed
    col = None
    P = e.parts
    bbs = []

    def add_stroke(pts, color, width=None, amp=1.4):
        sp = stroke_part(pts, color, width or float(spec.get("width", LINE_W)), seed + len(P), amp)
        P.append(sp)
        bbs.append(bbox_of(sp["pts"]))

    if t == "text":
        size = float(spec.get("size", 54))
        parts, bb = build_text_parts(str(spec.get("text", "")), spec.get("x", 960), spec.get("y", 540), size,
                                     _color(spec, "white"), spec.get("anchor", "c"), seed)
        P.extend(parts)
        bbs.append(bb)

    elif t in ("line", "arrow", "curve"):
        if t == "arrow":
            pts = bend_path(spec["from"], spec["to"], float(spec.get("bend", 0)))
            ar = spec.get("arrow", "end")
        else:
            pts = np.array(spec["pts"], float)
            if spec.get("smooth", t == "curve") and len(pts) > 2:
                pts = catmull(pts)
            ar = spec.get("arrow", "end" if t == "arrow" else "none")
        c = _color(spec, "white" if t != "curve" else "blue")
        if spec.get("dashed"):
            for d in dashed(pts):
                add_stroke(d, c)
        else:
            add_stroke(pts, c)
        hs = float(spec.get("head", 30))
        if ar in ("end", "both"):
            for h in arrow_head(pts, hs):
                add_stroke(h, c, amp=0.5)
        if ar == "both":
            for h in arrow_head(pts[::-1], hs):
                add_stroke(h, c, amp=0.5)

    elif t == "box":
        x, y, w, h = spec["x"], spec["y"], spec["w"], spec["h"]
        c = _color(spec, "white")
        rng = random.Random(seed)
        ov = 7
        j = lambda: rng.uniform(-3, 3)
        add_stroke([[x - ov, y + j()], [x + w + ov, y + j()]], c)
        add_stroke([[x + w + j(), y - ov], [x + w + j(), y + h + ov]], c)
        add_stroke([[x + w + ov, y + h + j()], [x - ov, y + h + j()]], c)
        add_stroke([[x + j(), y + h + ov], [x + j(), y - ov]], c)
        if spec.get("label"):
            parts, bb = build_text_parts(str(spec["label"]), x + w / 2, y + h / 2, float(spec.get("size", 44)),
                                         color_of(spec.get("label_color"), "white"), "c", seed)
            P.extend(parts)

    elif t == "stack":
        x, y, w, rh = spec["x"], spec["y"], spec["w"], spec.get("h", 70)
        rows = spec["rows"]
        c = _color(spec, "white")
        n = len(rows)
        H = rh * n
        rng = random.Random(seed)
        add_stroke([[x - 6, y], [x + w + 6, y]], c)
        add_stroke([[x + w, y - 5], [x + w, y + H + 5]], c)
        add_stroke([[x + w + 6, y + H], [x - 6, y + H]], c)
        add_stroke([[x, y + H + 5], [x, y - 5]], c)
        cols = spec.get("colors") or []
        for i, r in enumerate(rows):
            if i > 0:
                yy = y + i * rh + rng.uniform(-2, 2)
                add_stroke([[x, yy], [x + w, yy + rng.uniform(-2, 2)]], c)
            parts, bb = build_text_parts(str(r), x + w / 2, y + i * rh + rh / 2, float(spec.get("size", 40)),
                                         color_of(cols[i] if i < len(cols) else None, "white"), "c", seed)
            P.extend(parts)

    elif t == "circle":
        rx = float(spec.get("rx", spec.get("r", 60)))
        ry = float(spec.get("ry", spec.get("r", rx)))
        a = np.linspace(-0.3, 2 * math.pi + 0.25, 60)
        pts = np.c_[spec["x"] + rx * np.cos(a) * np.linspace(1.0, 1.05, 60),
                    spec["y"] + ry * np.sin(a) * np.linspace(1.0, 1.05, 60)]
        add_stroke(pts, _color(spec, "yellow"))

    elif t == "bracket":
        x, y, h = spec["x"], spec["y"], spec["h"]
        d = 16 if spec.get("side", "l") == "l" else -16
        add_stroke([[x + d, y], [x, y], [x, y + h], [x + d, y + h]], _color(spec, "yellow"), amp=0.8)

    elif t == "underline":
        add_stroke([[spec["x"], spec["y"]], [spec["x"] + spec["w"], spec["y"] + 2]], _color(spec, "white"), amp=1.0)

    elif t == "axis":
        x, y, w = spec["x"], spec["y"], spec["w"]
        c = _color(spec, "white")
        add_stroke([[x, y], [x + w, y]], c, amp=0.8)
        for h in arrow_head(np.array([[x, y], [x + w, y]]), 26):
            add_stroke(h, c, amp=0.3)
        for tk in spec.get("ticks", []):
            tx = x + float(tk.get("t", 0)) * (w - 30)
            add_stroke([[tx, y - 9], [tx, y + 9]], color_of(tk.get("tick_color"), "gray"), width=3.5, amp=0.2)
            if tk.get("label"):
                parts, bb = build_text_parts(str(tk["label"]), tx, y + 38, float(tk.get("size", 34)),
                                             color_of(tk.get("color"), "gray"), "c", seed)
                P.extend(parts)
                bbs.append(bb)

    elif t == "people":
        n = int(spec.get("n", 12))
        cols = int(spec.get("cols", max(3, int(math.sqrt(n * 1.8)))))
        sc = float(spec.get("scale", 1.0))
        c = _color(spec, "white")
        rng = random.Random(seed)
        rows = int(math.ceil(n / cols))
        step_x, step_y = 38 * sc, 40 * sc
        start_x = spec["x"] - (cols - 1) * step_x / 2
        start_y = spec["y"] - (rows - 1) * step_y / 2
        for i in range(n):
            r, cc = divmod(i, cols)
            px = start_x + cc * step_x + rng.uniform(-5, 5) + (step_x / 2 if r % 2 else 0)
            py = start_y + r * step_y + rng.uniform(-4, 4)
            a = np.linspace(0, 2 * math.pi + 0.3, 14)
            head = np.c_[px + 11 * sc * np.cos(a), py + 11 * sc * np.sin(a)]
            b = np.linspace(math.pi, 2 * math.pi, 10)
            body = np.c_[px + 15 * sc * np.cos(b), py + 34 * sc + 18 * sc * np.sin(b)]
            for pts in (head, body):
                sp = stroke_part(pts, c, 3.8, seed + i, 0.6, speed=1500)
                sp["cost"] = min(sp["cost"], 1.6 / max(n * 2, 1))
                P.append(sp)
                bbs.append(bbox_of(sp["pts"]))

    elif t == "net":
        x, y, w, h = spec["x"], spec["y"], spec["w"], spec["h"]
        cols = int(spec.get("cols", 4))
        rows = int(spec.get("rows", 5))
        c = _color(spec, "white")
        rng = random.Random(seed)
        grid = []
        for i in range(cols):
            col = []
            for j in range(rows):
                col.append((x + i * w / max(cols - 1, 1) + rng.uniform(-3, 3),
                            y + j * h / max(rows - 1, 1) + rng.uniform(-3, 3)))
            grid.append(col)
        for i in range(cols - 1):
            for j in range(rows):
                for jj in (j - 1, j, j + 1):
                    if 0 <= jj < rows:
                        sp = stroke_part([grid[i][j], grid[i + 1][jj]], c, 1.6, seed, 0.0, speed=4000)
                        P.append(sp)
        for col in grid:
            for (px, py) in col:
                a = np.linspace(0, 2 * math.pi + 0.2, 10)
                P.append(stroke_part(np.c_[px + 5.5 * np.cos(a), py + 5.5 * np.sin(a)], c, 3.0, seed, 0.0, speed=3000))
        bbs.append([x - 8, y - 8, x + w + 8, y + h + 8])
        tot = sum(p["cost"] for p in P)
        if tot > 1.4:
            for p in P:
                p["cost"] *= 1.4 / tot

    elif t == "dot":
        r = float(spec.get("r", 8))
        P.append({"k": "dot", "x": spec["x"], "y": spec["y"], "r": r, "c": _color(spec, "yellow"), "cost": 0.08})
        bbs.append([spec["x"] - r, spec["y"] - r, spec["x"] + r, spec["y"] + r])

    elif t in ("check", "cross"):
        s = float(spec.get("size", 40))
        x, y = spec["x"], spec["y"]
        if t == "check":
            add_stroke([[x - s * .5, y], [x - s * .1, y + s * .4], [x + s * .6, y - s * .5]], _color(spec, "green"), 6, 0.4)
        else:
            c = _color(spec, "coral")
            add_stroke([[x - s / 2, y - s / 2], [x + s / 2, y + s / 2]], c, 6, 0.4)
            add_stroke([[x + s / 2, y - s / 2], [x - s / 2, y + s / 2]], c, 6, 0.4)

    elif t == "icon":
        build_icon(e, spec, add_stroke, P, bbs)

    elif t == "chip":
        size = float(spec.get("size", 40))
        txt = str(spec.get("text", ""))
        tw, _h = cm_hand.measure(txt, size)
        icon = None
        iw = 0
        if spec.get("asset"):
            icon = assets.get(spec["asset"])
            if icon is None:
                warn("chip %s: asset %r not found" % (e.id, spec["asset"]))
            else:
                iw = size * 1.2 + 14
        w = tw + iw + 44
        h = size * 1.7
        x0, y0 = spec["x"] - w / 2, spec["y"] - h / 2
        tstrokes, _bb, pw, _n = cm_hand.write(txt, x0 + 22 + iw, spec["y"], size, "l", seed, bold=True)
        P.append({"k": "chip", "x": x0, "y": y0, "w": w, "h": h, "strokes": tstrokes, "pw": pw, "icon": icon, "iw": iw,
                  "cost": 0.15})
        bbs.append([x0, y0, x0 + w, y0 + h])

    elif t == "image":
        img = assets.get(spec.get("asset"))
        w = float(spec.get("w", 420))
        if img is None:
            warn("image %s: asset %r not found" % (e.id, spec.get("asset")))
            img = placeholder(str(spec.get("asset")))
        h = w * img.height / img.width
        x0, y0 = spec["x"] - w / 2, spec["y"] - h / 2
        P.append({"k": "image", "img": img, "x": x0, "y": y0, "w": w, "h": h, "cost": 0.15})
        bbs.append([x0, y0, x0 + w, y0 + h])

    elif t == "pointer":
        ang = spec.get("angle")
        if ang is None:
            ang = {"right": 0, "down": 90, "left": 180, "up": 270, "up-right": 315, "up-left": 225,
                   "down-right": 45, "down-left": 135}.get(spec.get("dir", "left"), 180)
        sc_ = float(spec.get("scale", 1.0))
        P.append({"k": "pointer", "at": spec["at"], "angle": float(ang), "scale": sc_, "cost": 0.0})
        a_ = math.radians(float(ang))
        tail = (spec["at"][0] - math.cos(a_) * 150 * sc_, spec["at"][1] - math.sin(a_) * 150 * sc_)
        # tip + tail (+ half arrow width) count as drawn content so the arrow is never cut off by the frame
        bbs.append([min(spec["at"][0], tail[0]) - 32, min(spec["at"][1], tail[1]) - 32,
                    max(spec["at"][0], tail[0]) + 32, max(spec["at"][1], tail[1]) + 32])

    elif t == "cutaway":
        e.cut = {"asset": spec.get("asset"), "fit": spec.get("fit", "contain"), "marks": spec.get("marks", [])}
        e.view = False

    else:
        warn("unknown element type %r (id %s)" % (t, e.id))

    e.bbox = union(bbs)
    e.finalize()
    return e


def build_icon(e, spec, add_stroke, P, bbs):
    name = spec.get("name", "cpu")
    x, y = spec["x"], spec["y"]
    s = float(spec.get("size", 90))
    c = _color(spec, "white")
    g = color_of(spec.get("fill", "green"), "green")

    def rect(x0, y0, w, h, color=c):
        add_stroke([[x0 - 3, y0], [x0 + w + 3, y0]], color, amp=0.6)
        add_stroke([[x0 + w, y0 - 3], [x0 + w, y0 + h + 3]], color, amp=0.6)
        add_stroke([[x0 + w + 3, y0 + h], [x0 - 3, y0 + h]], color, amp=0.6)
        add_stroke([[x0, y0 + h + 3], [x0, y0 - 3]], color, amp=0.6)

    def circ(cx, cy, r, color=c):
        a = np.linspace(0, 2 * math.pi + 0.3, 24)
        add_stroke(np.c_[cx + r * np.cos(a), cy + r * np.sin(a)], color, amp=0.5)

    if name == "cpu":
        rect(x - s / 2, y - s / 2, s, s, g)
        rect(x - s * .28, y - s * .28, s * .56, s * .56, g)
        for i in range(3):
            o = -s * .3 + i * s * .3
            add_stroke([[x + o, y - s / 2], [x + o, y - s / 2 - 14]], g, 3.5, 0.2)
            add_stroke([[x + o, y + s / 2], [x + o, y + s / 2 + 14]], g, 3.5, 0.2)
            add_stroke([[x - s / 2, y + o], [x - s / 2 - 14, y + o]], g, 3.5, 0.2)
            add_stroke([[x + s / 2, y + o], [x + s / 2 + 14, y + o]], g, 3.5, 0.2)
        bbs.append([x - s / 2 - 16, y - s / 2 - 16, x + s / 2 + 16, y + s / 2 + 16])
    elif name == "gpu":
        w, h = s * 1.5, s * .75
        rect(x - w / 2, y - h / 2, w, h)
        circ(x + w * .18, y, h * .32)
        circ(x + w * .18, y, h * .1)
        for i in range(4):
            add_stroke([[x - w / 2 + 8 + i * 9, y + h / 2], [x - w / 2 + 8 + i * 9, y + h / 2 + 14]], g, 3.5, 0.2)
        bbs.append([x - w / 2 - 4, y - h / 2 - 4, x + w / 2 + 4, y + h / 2 + 18])
    elif name == "ram":
        w, h = s * 1.5, s * .38
        P.append({"k": "fillrect", "x": x - w / 2, "y": y - h / 2, "w": w, "h": h, "c": g, "cost": 0.2})
        for i in range(4):
            add_stroke([[x - w * .4 + i * w * .22, y - h * .25], [x - w * .4 + i * w * .22 + w * .15, y - h * .25],
                        [x - w * .4 + i * w * .22 + w * .15, y + h * .25], [x - w * .4 + i * w * .22, y + h * .25],
                        [x - w * .4 + i * w * .22, y - h * .25]], (0, 80, 20), 3, 0.2)
        bbs.append([x - w / 2, y - h / 2, x + w / 2, y + h / 2])
    elif name == "ssd":
        w, h = s * 1.2, s * .8
        poly = [[x - w / 2 + 14, y - h / 2], [x + w / 2 + 14, y - h / 2], [x + w / 2 - 14, y + h / 2],
                [x - w / 2 - 14, y + h / 2], [x - w / 2 + 14, y - h / 2]]
        P.append({"k": "fillpoly", "pts": np.array(poly, float), "c": g, "cost": 0.2})
        bbs.append(bbox_of(poly))
    elif name == "cloud":
        pts = []
        for ang, rr, cx_, cy_ in ((200, .35, -.3, .1), (260, .45, -.05, -.05), (-10, .4, .3, .02)):
            pass
        a = np.linspace(math.pi * 0.9, math.pi * 2.1, 14)
        arc = lambda cx_, cy_, r, a0, a1: np.c_[cx_ + r * np.cos(np.linspace(a0, a1, 14)), cy_ + r * np.sin(np.linspace(a0, a1, 14))]
        path = np.vstack([arc(x - s * .35, y + s * .05, s * .28, math.pi * .5, math.pi * 1.5),
                          arc(x - s * .02, y - s * .12, s * .34, math.pi * 1.0, math.pi * 1.95),
                          arc(x + s * .38, y + s * .05, s * .26, -math.pi * .55, math.pi * .5),
                          [[x - s * .35, y + s * .33]]])
        add_stroke(path, c, amp=0.8)
        bbs.append([x - s * .65, y - s * .46, x + s * .65, y + s * .35])
    elif name == "server":
        w, h = s * .6, s * 1.1
        rect(x - w / 2, y - h / 2, w, h)
        for i in range(1, 4):
            add_stroke([[x - w / 2, y - h / 2 + i * h / 4], [x + w / 2, y - h / 2 + i * h / 4]], c, amp=0.6)
            circ(x + w * .28, y - h / 2 + i * h / 4 - h / 8, 4)
        bbs.append([x - w / 2 - 4, y - h / 2 - 4, x + w / 2 + 4, y + h / 2 + 4])
    elif name == "doc":
        w, h = s * .8, s * 1.05
        add_stroke([[x - w / 2, y - h / 2], [x + w / 6, y - h / 2], [x + w / 2, y - h / 5], [x + w / 2, y + h / 2],
                    [x - w / 2, y + h / 2], [x - w / 2, y - h / 2]], c, amp=0.7)
        for i in range(3):
            add_stroke([[x - w * .3, y - h * .1 + i * h * .18], [x + w * .3, y - h * .1 + i * h * .18]], c, 3.5, 0.3)
        bbs.append([x - w / 2, y - h / 2, x + w / 2, y + h / 2])
    elif name == "database":
        w, h = s * .9, s * 1.0
        a = np.linspace(0, 2 * math.pi + 0.2, 24)
        ell = lambda cy_: np.c_[x + w / 2 * np.cos(a), cy_ + h * .12 * np.sin(a)]
        dc = g if spec.get("fill") else c
        add_stroke(ell(y - h / 2 + h * .12), dc, amp=0.5)
        add_stroke([[x - w / 2, y - h / 2 + h * .12], [x - w / 2, y + h / 2 - h * .12]], dc, amp=0.5)
        add_stroke([[x + w / 2, y - h / 2 + h * .12], [x + w / 2, y + h / 2 - h * .12]], dc, amp=0.5)
        add_stroke(ell(y + h / 2 - h * .12)[len(a) // 2:], dc, amp=0.5)
        bbs.append([x - w / 2, y - h / 2, x + w / 2, y + h / 2])
    elif name == "user":
        a = np.linspace(0, 2 * math.pi + 0.3, 16)
        add_stroke(np.c_[x + s * .22 * np.cos(a), y - s * .3 + s * .22 * np.sin(a)], c, amp=0.5)
        b = np.linspace(math.pi, 2 * math.pi, 12)
        add_stroke(np.c_[x + s * .38 * np.cos(b), y + s * .5 + s * .4 * np.sin(b)], c, amp=0.5)
        bbs.append([x - s * .4, y - s * .55, x + s * .4, y + s * .5])
    else:
        rect(x - s / 2, y - s / 2, s, s)
        bbs.append([x - s / 2, y - s / 2, x + s / 2, y + s / 2])


def placeholder(name):
    img = Image.new("RGB", (1280, 720), (245, 245, 245))
    d = ImageDraw.Draw(img)
    f = get_font(54, ui=True)
    d.text((60, 300), "MISSING ASSET: " + name, fill=(200, 30, 30), font=f)
    return img


# ------------------------------------------------------------------ timeline
CAM_FILL = 0.90   # the composition may use at most 90% of the frame in each direction
AUTO_FILL = 0.84  # v2: the whole diagram so far fills 84% of the frame at rest (drift to 90%)
AUTO_ZMAX = 1.5   # v2: sparse canvases zoom in (no mostly-empty frames)
AUTO_DRIFT = 1.07  # v2: slow push-in per scene
KB_ZOOM = 0.10    # v2: cutaway Ken Burns push-in (fraction)
KB_PAN = 0.012    # v2: cutaway parallax drift (fraction of frame width)


def fit_camera(bb, fill=0.78, zmin=0.35, zmax=1.3):
    bw = max(bb[2] - bb[0], 1.0)
    bh = max(bb[3] - bb[1], 1.0)
    z = min(BASE_W * fill / bw, BASE_H * fill / bh)
    z = max(zmin, min(zmax, z))
    return ((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2, z)


def ease(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


class Timeline:
    """Builds elements/camera from a (timed or untimed) storyboard."""

    def __init__(self, sb, base_dir=".", timed=True, warn=None, size=(1280, 720)):
        self.warnings = []
        self.size = size
        self.mode = "portrait" if size[1] > size[0] else "landscape"
        self.warn = warn or (lambda m: self.warnings.append(m))
        self.sb = sb
        self.timed = timed
        self.assets = {}
        for k, pth in (sb.get("assets") or {}).items():
            full = pth if os.path.isabs(pth) else os.path.join(base_dir, pth)
            try:
                im_ = Image.open(full)
                if im_.mode in ("RGBA", "LA", "P"):
                    im_ = im_.convert("RGBA")
                    onblack = Image.new("RGBA", im_.size, (0, 0, 0, 255))
                    onblack.alpha_composite(im_)
                    im_ = onblack
                self.assets[k] = im_.convert("RGB")
            except Exception as ex:  # noqa
                self.warn("asset %r (%s) could not be opened: %s" % (k, full, ex))
        self.els = []
        self.cuts = []   # cutaway Els
        self.scenes = []
        epoch = -1
        idx = 0
        for si, sc in enumerate(sb.get("scenes", [])):
            if si == 0 or sc.get("canvas", "continue") == "new":
                epoch += 1
            self.scenes.append({"i": si, "epoch": epoch, "t0": sc.get("t0", 0.0), "t1": sc.get("t1", 0.0),
                                "id": sc.get("id", "s%d" % si)})
            for spec in sc.get("elements", []):
                e = build_element(spec, idx, epoch, si, self.assets, self.warn)
                idx += 1
                e.t = spec.get("t")
                e.t_remove = spec.get("t_remove")
                e.spec_marks = spec.get("marks", [])
                if e.type == "cutaway":
                    self.cuts.append(e)
                self.els.append(e)
        self.duration = float(sb.get("meta", {}).get("duration", 0))
        # camera moves: scene `camera` keyframes, grouped by canvas (epoch)
        self.moves = {}
        self.moves_epochs = set()
        for si, sc in enumerate(sb.get("scenes", [])):
            for kf in sc.get("camera", []) or []:
                ep = self.scenes[si]["epoch"]
                if kf.get("t") is None and isinstance(kf.get("at"), (int, float)):
                    kf["t"] = self.scenes[si]["t0"] + float(kf["at"])   # numeric time, no alignment needed
                self.moves_epochs.add(ep)
                self.moves.setdefault(ep, []).append(kf)
        self._schedule()
        self.first_t = {}
        for ep, lst in self.by_epoch.items():
            if lst:
                self.first_t[ep] = min(e.t for e in lst)
        self.moves = {}
        if self.timed:
            if self.mode == "portrait":
                self._portrait_pen_moves()
            else:
                self._pen_moves()
        self._camera()

    # -------- timing
    def _schedule(self):
        by_scene = {}
        for e in self.els:
            by_scene.setdefault(e.scene, []).append(e)
        for si, lst in by_scene.items():
            sc = self.scenes[si]
            prev = None
            for e in lst:
                if not self.timed:
                    e.t = (e.idx + 1) * 0.001
                    e.dur = 0.0 if e.type != "pointer" else 0.0
                    if e.type == "pointer":
                        e.hold = 1e9
                if e.t is None:
                    e.t = (prev.t + max(prev.dur, 0.2) + 0.12) if prev is not None else sc["t0"] + 0.15
                elif prev is not None and e.type != "pointer" and prev.type != "pointer" and abs(e.t - prev.t) < 0.06:
                    e.t = prev.t + prev.dur + 0.08
                if e.type != "pointer" and e.type != "cutaway":
                    prev = e
        # cutaways: resolve end & shift canvas elements that would draw underneath them
        for c in self.cuts:
            c.t_end = float(c.spec.get("t_end", c.t + float(c.spec.get("dur", 6.0))))
        for e in self.els:
            if e.type == "cutaway":
                continue
            for c in self.cuts:
                if c.t - 1e-6 <= e.t < c.t_end and self.timed:
                    e.t = c.t_end + 0.05
        self.els.sort(key=lambda e: (e.t, e.idx))
        self.by_epoch = {}
        for e in self.els:
            if e.type != "cutaway":
                self.by_epoch.setdefault(e.epoch, []).append(e)
        for lst in self.by_epoch.values():
            lst.sort(key=lambda e: (e.z, e.t, e.idx))
        if not self.timed:
            self.duration = 1.0

    def all_list(self):
        """v3: every drawn element of every chapter, so nothing is wiped between chapters."""
        if getattr(self, "_all", None) is None:
            self._all = sorted([e for lst in self.by_epoch.values() for e in lst], key=lambda e: (e.z, e.t, e.idx))
        return self._all

    def epoch_at(self, t):
        """The canvas of the scene whose window is open at t. v9: the switch happens when the window opens.
        (v2-v8 kept the previous canvas until the new canvas drew its first element, which re-showed the old frame
        after every title card.)"""
        ep = 0
        for s in self.scenes:
            if s["t0"] <= t + 1e-9:
                ep = s["epoch"]
        return ep

    # -------- camera
    def _visible(self, ep, t, view_only=True):
        out = []
        for e in self.by_epoch.get(ep, []):
            if e.t > t + 1e-9:
                continue
            if e.t_remove is not None and t >= e.t_remove:
                continue
            if view_only and not e.view:
                continue
            out.append(e)
        return out

    def epoch_bbox(self, ep, upto_scene=None):
        """Bounding box of everything (incl. red-pointer tips/tails) that is ever drawn on canvas `ep`."""
        lst = [e for e in self.by_epoch.get(ep, []) if e.type != "cutaway" and e.bbox
               and (upto_scene is None or e.scene <= upto_scene)]
        return union([e.bbox for e in lst])

    def _auto_moves(self):
        """v2 landscape camera: per scene, a push-in onto the whole diagram drawn so far, then a slow drift."""
        for ep, lst in self.by_epoch.items():
            for s in self.scenes:
                if s["epoch"] != ep:
                    continue
                si = s["i"]
                cum = union([e.bbox for e in lst if e.scene <= si and e.type != "cutaway" and e.bbox])
                if cum is None:
                    continue
                cx, cy, z = fit_camera(cum, fill=AUTO_FILL, zmin=0.3, zmax=AUTO_ZMAX)
                t0, t1 = s["t0"], s["t1"]
                dur = max(0.5, t1 - t0)
                self.moves.setdefault(ep, []).append({"t": t0 + 0.15, "to": [cx, cy], "zoom": z, "ease": 1.6})
                self.moves[ep].append({"t": t0 + 0.5 * dur, "to": [cx, cy], "zoom": z * AUTO_DRIFT,
                                       "ease": 0.45 * dur})

    def _portrait_moves(self):
        """v2 portrait camera: the window is the full page height and follows the pen horizontally."""
        W, H = self.size
        self.world_w = max(BASE_W, max([e.bbox[2] for lst in self.by_epoch.values() for e in lst if e.bbox]
                                        or [BASE_W])) + 60
        self.zc = (H / BASE_H) * (BASE_W / W)          # camera zoom so that page height fills the frame
        self.win_w = W * BASE_H / H                   # visible page width (world px)
        for ep, lst in self.by_epoch.items():
            cur = None
            for e in sorted(lst, key=lambda x: x.t):
                if not e.bbox:
                    continue
                bx = (e.bbox[0] + e.bbox[2]) / 2
                bx = max(self.win_w / 2, min(self.world_w - self.win_w / 2, bx))
                if cur is None:
                    cur = bx
                    self._first_x = getattr(self, "_first_x", {})
                    self._first_x[ep] = bx
                    continue
                if abs(bx - cur) > self.win_w * 0.25:
                    self.moves.setdefault(ep, []).append({"t": e.t - 0.25, "to": [bx, BASE_H / 2],
                                                          "zoom": self.zc, "ease": 0.7})
                    cur = bx

    def _inside(self, cur, bb, win, margin):
        """True when bounding box bb lies fully inside the window centred at cur=(cx, cy) of size win=(ww, wh)."""
        cx, cy = cur[0], cur[1]
        ww, wh = win
        return (bb[0] >= cx - ww / 2 + margin and bb[2] <= cx + ww / 2 - margin
                and bb[1] >= cy - wh / 2 + margin and bb[3] <= cy + wh / 2 - margin)

    def _groups(self, els):
        """Consecutive elements drawn within 3 s of the group's first element form one beat."""
        out, i = [], 0
        while i < len(els):
            j = i
            while j + 1 < len(els) and els[j + 1].t - els[i].t < 3.0:
                j += 1
            out.append((els[i], els[i:j + 1]))
            i = j + 1
        return out

    def _pen_moves(self):
        """v4 landscape camera: fast pans and tilts that follow the pen; zoom fitted to each group (labels stay on screen)."""
        self.moves = {}
        for ep, lst in self.by_epoch.items():
            els = sorted([e for e in lst if e.bbox and e.type != "pointer"], key=lambda e: e.t)
            if not els:
                continue
            cx, cy, z = fit_camera(els[0].bbox, fill=0.8, zmin=0.45, zmax=1.5)
            cur = (cx, cy, z)
            for first, group in self._groups(els):
                gb = union([g.bbox for g in group])
                # v5: also frame the earlier labels that sit beside this beat (no half-cut neighbours)
                nb = [x.bbox for x in els if x.t <= first.t and x.bbox
                      and x.bbox[0] < gb[2] + 300 and x.bbox[2] > gb[0] - 300
                      and x.bbox[1] < gb[3] + 300 and x.bbox[3] > gb[1] - 300]
                gb = union([gb] + nb)
                win = (BASE_W / cur[2], BASE_H / cur[2])
                if all(self._inside((cur[0], cur[1]), g.bbox, win, 60) for g in group) and \
                        all(self._inside((cur[0], cur[1]), b, win, 30) for b in nb):
                    continue                      # the whole beat is already on screen: no move
                gcx, gcy, gz = fit_camera(gb, fill=0.8, zmin=0.45, zmax=1.5)
                # v6: pull in any earlier label the frame would cut at its edge (only while the zoom stays readable)
                g0, z0 = (gb, (gcx, gcy, gz)), gz
                for _ in range(6):
                    hw, hh = BASE_W / gz / 2, BASE_H / gz / 2
                    wb = [gcx - hw, gcy - hh, gcx + hw, gcy + hh]
                    cut = [x.bbox for x in els if x.t <= first.t + 3.0 and x.bbox
                           and x.bbox[0] < wb[2] and x.bbox[2] > wb[0] and x.bbox[1] < wb[3] and x.bbox[3] > wb[1]
                           and not (x.bbox[0] >= wb[0] + 20 and x.bbox[2] <= wb[2] - 20
                                    and x.bbox[1] >= wb[1] + 20 and x.bbox[3] <= wb[3] - 20)]
                    if not cut:
                        break
                    gb = union([gb] + cut)
                    gcx, gcy, gz = fit_camera(gb, fill=0.8, zmin=0.45, zmax=1.5)
                if gz < max(0.6, 0.6 * z0):
                    gb, (gcx, gcy, gz) = g0
                self.moves.setdefault(ep, []).append({"t": max(0.0, first.t - 0.25), "to": [gcx, gcy],
                                                      "zoom": gz, "ease": 0.7})
                cur = (gcx, gcy, gz)

    def _portrait_pen_moves(self):
        """v4 portrait camera: 800 px-tall window that pans and tilts with the pen; the frame is always full."""
        W, H = self.size
        WIN_H = 800.0
        z_eff = H / WIN_H                              # page px -> frame px
        self.zc = z_eff * BASE_W / W                   # camera zoom parameter for render
        ww, wh = W / z_eff, WIN_H
        self.win_w = ww
        self.world_w = max(BASE_W, max([e.bbox[2] for lst in self.by_epoch.values() for e in lst if e.bbox]
                                       or [BASE_W])) + 60
        self._first_x, self._first_y = {}, {}

        def clamp(x, y):
            x = max(ww / 2, min(self.world_w - ww / 2, x))
            y = max(wh / 2, min(BASE_H - wh / 2, y))
            return x, y

        for ep, lst in self.by_epoch.items():
            els = sorted([e for e in lst if e.bbox and e.type != "pointer"], key=lambda e: e.t)
            if not els:
                continue
            x0, y0 = clamp((els[0].bbox[0] + els[0].bbox[2]) / 2, (els[0].bbox[1] + els[0].bbox[3]) / 2)
            self._first_x[ep], self._first_y[ep] = x0, y0
            cur = (x0, y0)
            for first, group in self._groups(els):
                if all(self._inside(cur, g.bbox, (ww, wh), 40) for g in group):
                    continue
                gb = union([g.bbox for g in group])
                tx, ty = clamp((gb[0] + gb[2]) / 2, (gb[1] + gb[3]) / 2)
                self.moves.setdefault(ep, []).append({"t": max(0.0, first.t - 0.25), "to": [tx, ty],
                                                      "zoom": self.zc, "ease": 0.7})
                cur = (tx, ty)

    def _camera(self):
        """Camera path per canvas. The default view fits the whole canvas (centred, never zoomed in past 1.0).
        Scene `camera` keyframes ({t, to:[x,y], zoom, ease}) then move the view: each move eases from wherever the
        camera is at its start time to the keyframe view over `ease` seconds. A new move that starts before the
        previous one settles interrupts it from its current position, so the camera never jumps."""
        self.cam = {}
        self.zoom = {}
        for ep in self.by_epoch:
            bb = self.epoch_bbox(ep)
            if bb is None:
                continue
            if self.mode == "portrait":
                fx = getattr(self, "_first_x", {}).get(ep, BASE_W / 2)
                fy = getattr(self, "_first_y", {}).get(ep, BASE_H / 2)
                target = (fx, fy, self.zc)
            else:
                target = fit_camera(bb, fill=AUTO_FILL, zmin=0.3, zmax=AUTO_ZMAX)
            self.zoom[ep] = target[2]
            states = [(0.0, 0.0, target, target)]
            if self.timed:
                keys = sorted([k for k in self.moves.get(ep, []) if k.get("t") is not None], key=lambda k: float(k["t"]))
                for k in keys:
                    t = float(k["t"])
                    dur = max(0.05, float(k.get("ease", 0.7)))
                    pos = self._eval(states, t)
                    to = k.get("to")
                    nx, ny = (float(to[0]), float(to[1])) if to else (pos[0], pos[1])
                    nz = max(0.2, min(6.0, float(k["zoom"]) if k.get("zoom") is not None else target[2]))
                    ts, te, a, b = states[-1]
                    if te > t:                       # interrupted: the old move ends where the new one starts
                        states[-1] = (ts, t, a, pos)
                    states.append((t, t + dur, pos, (nx, ny, nz)))
            self.cam[ep] = states

    @staticmethod
    def _eval(states, t):
        if not states:
            return (BASE_W / 2, BASE_H / 2, 1.0)
        st = None
        for s in states:
            if s[0] <= t + 1e-9:
                st = s
            else:
                break
        if st is None:
            return states[0][3]
        ts, te, a, b = st
        if te <= ts or t >= te:
            return b
        u = ease((t - ts) / (te - ts))
        z = math.exp(math.log(a[2]) * (1 - u) + math.log(b[2]) * u)
        return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, z)

    def camera_at(self, ep, t):
        return self._eval(self.cam.get(ep, []), t)

    # -------- frame state / description
    def active_cut(self, t):
        for i, c in enumerate(self.cuts):
            if c.t - 1e-9 <= t < c.t_end:
                return i, c
        return -1, None

    def descr(self, t):
        ci, c = self.active_cut(t)
        if c is not None:
            marks = tuple(1 if (m.get("t") is not None and t >= m["t"] and t < m["t"] + float(m.get("hold", 1.6))) else 0
                          for m in c.spec_marks)
            u = round(max(0.0, min(1.0, (t - c.t) / max(1e-6, c.t_end - c.t))), 3)
            return ("cut", ci, marks, u)
        ep = self.epoch_at(t)
        cam = self.camera_at(ep, t)
        prog = []
        for e in self.by_epoch.get(ep, []):   # v9: the same elements render_frame draws
            if e.t > t + 1e-9:
                continue
            if e.t_remove is not None and t >= e.t_remove:
                continue
            if e.type == "pointer":
                if t >= e.t + e.hold:
                    continue
                prog.append((e.idx, 1))
                continue
            p = 1.0 if e.dur <= 0 else min(1.0, (t - e.t) / e.dur)
            prog.append((e.idx, round(p, 3)))
        return (ep, round(cam[0], 1), round(cam[1], 1), round(cam[2], 4), tuple(prog))


# ------------------------------------------------------------------ drawing
class Ctx:
    def __init__(self, W, H, ss, cam):
        self.W, self.H, self.ss = W, H, ss
        self.img = Image.new("RGB", (int(W * ss), int(H * ss)), (0, 0, 0))
        self.d = ImageDraw.Draw(self.img)
        cx, cy, z = cam
        self.z = z * W / BASE_W
        self.cx, self.cy = cx, cy
        self.k = self.z * ss          # world -> ss pixels (scale)
        self.ui = (W / BASE_W) * ss    # constant-size screen-space scale

    def sp(self, P):
        P = np.asarray(P, float)
        return np.c_[(P[:, 0] - self.cx) * self.k + self.W * self.ss / 2,
                     (P[:, 1] - self.cy) * self.k + self.H * self.ss / 2]

    def sxy(self, x, y):
        return ((x - self.cx) * self.k + self.W * self.ss / 2, (y - self.cy) * self.k + self.H * self.ss / 2)


def draw_stroke(ctx, pts, width, color, frac):
    if frac <= 0:
        return
    P = pts
    if len(P) < 2:
        return
    if frac < 1:
        seg = np.hypot(*np.diff(P, axis=0).T)
        cum = np.r_[0, np.cumsum(seg)]
        target = frac * cum[-1]
        k = int(np.searchsorted(cum, target))
        if k <= 0:
            return
        a, b = P[k - 1], P[min(k, len(P) - 1)]
        r = (target - cum[k - 1]) / max(cum[min(k, len(P) - 1)] - cum[k - 1], 1e-9)
        P = np.vstack([P[:k], a + (b - a) * r])
    S = ctx.sp(P)
    w = max(1.6, width * ctx.k)
    pl = [tuple(p) for p in S]
    ctx.d.line(pl, fill=color, width=int(round(w)), joint="curve")
    r = w / 2
    for p in (pl[0], pl[-1]):
        ctx.d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=color)


def draw_text(ctx, part, p):
    if p <= 0:
        return
    px = part["size"] * ctx.k
    f = get_font(px)
    s = part["s"]
    w = f.getlength(s)
    h = px * 1.4
    mask = Image.new("L", (int(w) + 12, int(h) + 8), 0)
    ImageDraw.Draw(mask).text((6, 2), s, fill=255, font=f)
    if p < 1:
        cut = int(6 + p * (w + 2))
        ImageDraw.Draw(mask).rectangle([cut, 0, mask.width, mask.height], fill=0)
    x, y = ctx.sxy(part["x"], part["y"])
    ctx.img.paste(tuple(part["c"]), (int(round(x - 6)), int(round(y - 2))), mask)


def draw_chip(ctx, part, p):
    x, y = ctx.sxy(part["x"], part["y"])
    w, h = part["w"] * ctx.k, part["h"] * ctx.k
    a = max(0.0, min(1.0, p))
    bg = tuple(int(v * a) for v in (46, 46, 50))
    ctx.d.rounded_rectangle([x, y, x + w, y + h], radius=h * 0.22, fill=bg)
    col = tuple(int(255 * a) for _ in range(3))
    for pts in part["strokes"]:
        draw_stroke(ctx, pts, part["pw"], col, 1.0)
    if part.get("icon") is not None:
        isz = int(part["size"] * 1.2 * ctx.k)
        ic = part["icon"].resize((isz, isz))
        ctx.img.paste(ic, (int(x + 18 * ctx.k), int(y + (h - isz) / 2)))


def draw_image(ctx, part, p):
    x, y = ctx.sxy(part["x"], part["y"])
    w, h = int(part["w"] * ctx.k), int(part["h"] * ctx.k)
    if w < 2 or h < 2:
        return
    im = part["img"].resize((w, h), Image.LANCZOS)
    if p < 1:
        im = Image.eval(im, lambda v: int(v * max(p, 0)))
    ctx.img.paste(im, (int(x), int(y)))


POINTER_SHAPE = np.array([(-130, -9), (-52, -9), (-52, -29), (0, 0), (-52, 29), (-52, 9), (-130, 9)], float)


def draw_pointer(ctx, tip_xy, angle, scale=1.0):
    a = math.radians(angle)
    R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    pts = (POINTER_SHAPE * scale * ctx.ui) @ R.T + np.array(tip_xy)
    ctx.d.polygon([tuple(p) for p in pts], fill=POINTER_RED)


def draw_element(ctx, e, t):
    tau = max(0.0, t - e.t)
    if e.type == "pointer":
        part = e.parts[0]
        draw_pointer(ctx, ctx.sxy(*part["at"]), part["angle"], part["scale"])
        return
    s = e.cost
    if s <= 0:
        return
    frac = 1.0 if e.dur <= 0 else min(1.0, tau / e.dur)
    left = frac * s
    for part in e.parts:
        c = part["cost"]
        p = 1.0 if c <= 0 else max(0.0, min(1.0, left / c))
        left -= c
        k = part["k"]
        if p <= 0:
            break
        if k == "stroke":
            draw_stroke(ctx, part["pts"], part["w"], part["c"], p)
        elif k == "text":
            draw_text(ctx, part, p)
        elif k == "dot":
            x, y = ctx.sxy(part["x"], part["y"])
            r = part["r"] * ctx.k * p
            ctx.d.ellipse([x - r, y - r, x + r, y + r], fill=part["c"])
        elif k == "chip":
            draw_chip(ctx, part, p)
        elif k == "image":
            draw_image(ctx, part, p)
        elif k == "fillrect":
            x, y = ctx.sxy(part["x"], part["y"])
            ctx.d.rectangle([x, y, x + part["w"] * ctx.k, y + part["h"] * ctx.k * p], fill=part["c"])
        elif k == "fillpoly":
            ctx.d.polygon([tuple(q) for q in ctx.sp(part["pts"])], fill=tuple(int(v * p) for v in part["c"]))


def portrait_backdrop(tl, name, img, W, H, ss):
    key = (name, W, H, ss)
    cache = tl.__dict__.setdefault("_bg_cache", {})
    if key not in cache:
        r = max(W / img.width, H / img.height)
        big = img.resize((int(img.width * r) + 1, int(img.height * r) + 1), Image.BILINEAR)
        x = (big.width - W) // 2
        y = (big.height - H) // 2
        bg = big.crop((x, y, x + W, y + H)).resize((int(W * ss), int(H * ss)), Image.BILINEAR)
        bg = bg.filter(ImageFilter.GaussianBlur(28 * ss))
        cache[key] = ImageEnhance.Brightness(bg).enhance(0.6)
    return cache[key]


TITLE_NUMBER_RGB = (255, 255, 255)   # v7 chapter title card: plain white number ...
TITLE_TEXT_RGB = (200, 200, 200)     # ... and light grey chapter name; no colour, no effects


def _fit_title_font(ctx, text, px, max_w):
    """Largest font size (<= px, ss pixels) whose rendered width fits max_w."""
    while px > 8:
        font = get_font(px)
        bb = ctx.d.textbbox((0, 0), text, font=font)
        if bb[2] - bb[0] <= max_w:
            return font, bb
        px = int(px * 0.92)
    font = get_font(8)
    return font, ctx.d.textbbox((0, 0), text, font=font)


def _place_title_text(ctx, font, bb, cx, cy, text, color):
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    ctx.d.text((cx - w / 2.0 - bb[0], cy - h / 2.0 - bb[1]), text, font=font, fill=color)


def draw_titlecard(ctx, c):
    """Chapter title card: black frame, 'Chapter N' above the chapter name, centred. Hard cut in and out."""
    W, H, ss = ctx.W, ctx.H, ctx.ss
    label = "Chapter %s" % c.spec.get("number", "")
    title = str(c.spec.get("title", ""))
    max_w = W * ss * 0.86
    cx = W * ss / 2.0
    f1, b1 = _fit_title_font(ctx, label, int(H * ss * 0.12), max_w)
    f2, b2 = _fit_title_font(ctx, title, int(H * ss * 0.065), max_w)
    _place_title_text(ctx, f1, b1, cx, H * ss * 0.44, label, TITLE_NUMBER_RGB)
    _place_title_text(ctx, f2, b2, cx, H * ss * 0.58, title, TITLE_TEXT_RGB)


def draw_cutaway(ctx, c, t, tl):
    if c.spec.get("kind") == "titlecard":
        draw_titlecard(ctx, c)
        return
    img = tl.assets.get(c.cut["asset"]) or placeholder(str(c.cut["asset"]))
    W, H, ss = ctx.W, ctx.H, ctx.ss
    box_w, box_h = W * 0.86, H * 0.86
    r = min(box_w / img.width, box_h / img.height)
    if c.cut["fit"] == "cover":
        r = max(W / img.width, H / img.height)
    dur = max(1e-6, c.t_end - c.t)
    u = max(0.0, min(1.0, (t - c.t) / dur))
    kb = 1.0 + KB_ZOOM * ease(u)                       # slow push-in on the still
    r = r * kb
    w, h = img.width * r, img.height * r
    x0 = (W - w) / 2 + (u - 0.5) * KB_PAN * W           # slight parallax drift
    y0 = (H - h) / 2
    if W < H:
        ctx.img.paste(portrait_backdrop(tl, c.cut["asset"], img, W, H, ss), (0, 0))
    im = img.resize((max(2, int(w * ss)), max(2, int(h * ss))), Image.LANCZOS)
    ctx.img.paste(im, (int(x0 * ss), int(y0 * ss)))
    for m in c.spec_marks:
        mt = m.get("t")
        if mt is None or not (mt <= t < mt + float(m.get("hold", 1.6))):
            continue
        ax, ay = m["at"]
        ang = m.get("angle")
        if ang is None:
            ang = {"right": 0, "down": 90, "left": 180, "up": 270, "up-right": 315, "up-left": 225,
                   "down-right": 45, "down-left": 135}.get(m.get("dir", "left"), 180)
        draw_pointer(ctx, ((x0 + ax * w) * ss, (y0 + ay * h) * ss), float(ang), float(m.get("scale", 1.0)))


def render_frame(tl, t, W, H, ss):
    ci, c = tl.active_cut(t)
    if c is not None:
        ctx = Ctx(W, H, ss, (BASE_W / 2, BASE_H / 2, 1.0))
        draw_cutaway(ctx, c, t, tl)
    else:
        ep = tl.epoch_at(t)
        ctx = Ctx(W, H, ss, tl.camera_at(ep, t))
        # v9: only this canvas is drawn. Earlier canvases (chapters) are not drawn again after a card or a new window.
        for e in tl.by_epoch.get(ep, []):
            if e.t > t + 1e-9:
                continue
            if e.t_remove is not None and t >= e.t_remove:
                continue
            if e.type == "pointer" and t >= e.t + e.hold:
                continue
            draw_element(ctx, e, t)
    img = ctx.img if ss == 1 else ctx.img.resize((W, H), Image.LANCZOS)
    return img


# ------------------------------------------------------------------ video
_TL = None


def _init(sb, base_dir, size):
    global _TL
    _TL = Timeline(sb, base_dir, timed=True, warn=lambda m: None, size=size)


def _job(args):
    t, W, H, ss = args
    return render_frame(_TL, t, W, H, ss).tobytes()


def render_video(sb, base_dir, audio, out, size=(1280, 720), fps=30, ss=2, procs=None, log=print):
    W, H = size
    tl = Timeline(sb, base_dir, timed=True, warn=lambda m: log("warn: " + m), size=size)
    dur = tl.duration
    if audio and dur <= 0:
        dur = audio_duration(audio)
    dur = max(dur, 1.0)
    n = int(math.ceil(dur * fps))
    keys, runs = [], []
    for k in range(n):
        d = tl.descr(k / fps)
        if keys and d == keys[-1]:
            runs[-1][1] += 1
        else:
            keys.append(d)
            runs.append([k / fps, 1])
    log("frames: %d total, %d unique to render (%.0f%% reused)" % (n, len(runs), 100 * (1 - len(runs) / max(n, 1))))
    ff = find_ffmpeg()
    cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
           "-r", str(fps), "-i", "-"]
    if audio:
        cmd += ["-i", audio]
    cmd += ["-map", "0:v"] + (["-map", "1:a"] if audio else []) + ["-c:v", "libx264", "-preset", "medium", "-crf", "18",
                                                                     "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    if audio:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += [out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    procs = procs or max(1, (os.cpu_count() or 2) - 1)
    jobs = [(r[0], W, H, ss) for r in runs]
    done = 0
    with Pool(procs, initializer=_init, initargs=(sb, base_dir, size)) as pool:
        for (r, data) in zip(runs, pool.imap(_job, jobs, chunksize=4)):
            for _ in range(r[1]):
                proc.stdin.write(data)
            done += 1
            if done % 100 == 0:
                log("  rendered %d/%d unique frames" % (done, len(runs)))
    proc.stdin.close()
    proc.wait()
    log("wrote %s" % out)
    return out


def audio_duration(path):
    """Duration via ffmpeg only (no ffprobe needed - works with the pip-bundled ffmpeg too)."""
    import re
    r = subprocess.run([find_ffmpeg(), "-hide_banner", "-i", path], capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", r.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


# ------------------------------------------------------------------ preview / lint
def preview(sb, base_dir, outdir, size=(1280, 720), log=print):
    os.makedirs(outdir, exist_ok=True)
    tl = Timeline(sb, base_dir, timed=False, warn=lambda m: log("warn: " + m))
    paths = []
    for s in tl.scenes:
        ep, si = s["epoch"], s["i"]
        els = [e for e in tl.by_epoch.get(ep, []) if e.scene <= si and e.type != "pointer" and e.t_remove is None]
        ptrs = [e for e in tl.by_epoch.get(ep, []) if e.scene == si and e.type == "pointer"]
        cam = tl.camera_at(ep, 0.0)   # the same static camera the final video uses for this whole canvas
        ctx = Ctx(size[0], size[1], 2, cam)
        for e in els:
            e.t, e.dur = 0.0, 0.0
            draw_element(ctx, e, 1.0)
        for e in ptrs:
            draw_element(ctx, e, 0.0)
        img = ctx.img.resize(size, Image.LANCZOS)
        d = ImageDraw.Draw(img)
        d.text((12, 8), "%s  [canvas %d]" % (s["id"], ep), fill=(90, 90, 90), font=get_font(22, ui=True))
        p = os.path.join(outdir, "preview_%02d_%s.png" % (si, s["id"]))
        img.save(p)
        paths.append(p)
    for i, c in enumerate(tl.cuts):
        for m in c.spec_marks:
            m["t"] = 0.0
            m["hold"] = 1e9
        ctx = Ctx(size[0], size[1], 2, (BASE_W / 2, BASE_H / 2, 1.0))
        draw_cutaway(ctx, c, 0.0, tl)
        img = ctx.img.resize(size, Image.LANCZOS)
        p = os.path.join(outdir, "preview_cutaway_%02d_%s.png" % (i, c.spec.get("asset")))
        img.save(p)
        paths.append(p)
    return paths


def lint(sb, base_dir, log=print):
    issues = []
    tl = Timeline(sb, base_dir, timed=False, warn=lambda m: issues.append(m))
    boxy = ("text", "box", "stack", "chip", "image", "icon", "net", "people")
    for ep, lst in tl.by_epoch.items():
        items = [e for e in lst if e.type in boxy and e.bbox]
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i].bbox, items[j].bbox
                ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
                iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
                inter = ix * iy
                smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])) or 1
                if inter / smaller > 0.30 and not (items[i].type == "box" or items[j].type == "box"):
                    if "stack" in (items[i].type, items[j].type):
                        continue
                    issues.append("overlap: %s (%s) and %s (%s) overlap %.0f%%" % (
                        items[i].id, items[i].type, items[j].id, items[j].type, 100 * inter / smaller))
    # the default view must show the whole canvas at a readable size; canvases with camera moves may pan/zoom to reveal parts
    for ep, z in sorted(tl.zoom.items()):
        if z < 0.80 and ep not in tl.moves_epochs:
            bb = tl.epoch_bbox(ep)
            issues.append("canvas %d is too big for the frame (the static camera must shrink everything to %.0f%%; text becomes tiny). "
                          "Compose it inside ~1650x950 around (960,540) or start a new canvas. bbox=%s" % (ep, z * 100, [round(v) for v in bb]))
    return issues
