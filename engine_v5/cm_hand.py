"""cm_hand - our own single-stroke "marker" handwriting font (no system fonts needed, works on any OS).

Every glyph is a set of pen strokes in a small unit grid (y up, baseline 0):
    x-height 4 · cap-height 6.6 · ascender 7 · descender -2.6
Text is therefore *really written*: the renderer replays the strokes in pen order, exactly like the live handwriting in the
reference videos, and every letter gets a tiny deterministic random rotation / size / baseline jitter so it looks hand-made.
"""
import math, random, unicodedata
import numpy as np

CAP = 6.6          # cap height in glyph units
XH = 4.0
TRACK = 0.85       # letter spacing (units)
SPACE = 2.1        # word space (units)
SLANT = 0.09       # shear (handwriting lean)


def arc(cx, cy, rx, ry, a0, a1, step=14):
    n = max(6, int(abs(a1 - a0) / step))
    return [(cx + rx * math.cos(math.radians(a)), cy + ry * math.sin(math.radians(a)))
            for a in np.linspace(a0, a1, n + 1)]


def S(*pts):   # smooth (Catmull-Rom) stroke through the points
    return ("S", list(pts))


def L(*pts):   # straight polyline
    return ("L", list(pts))


def D(*pts):   # dense point list (already sampled) - drawn as is
    return ("L", list(pts[0]) if len(pts) == 1 and isinstance(pts[0], list) else list(pts))


def dot(x, y, r=0.28):
    return ("L", arc(x, y, r, r, 0, 360, 60))


G = {}   # char -> (advance_width_units, [strokes])


def g(ch, w, *strokes):
    G[ch] = (w, list(strokes))


# ------------------------------------------------------------------ lowercase
g("a", 4.1, D(arc(1.8, 2.0, 1.7, 2.0, 50, 405)), L((3.5, 4.0), (3.5, 0.0), (3.9, 0.15)))
g("b", 4.0, L((0.0, 7.0), (0.0, 0.0)), D(arc(1.9, 2.0, 1.9, 2.0, 170, -165)))
g("c", 3.7, D(arc(1.95, 2.0, 1.85, 2.0, 42, 318)))
g("d", 4.3, D(arc(1.9, 2.0, 1.85, 2.0, 48, 405)), L((3.75, 7.0), (3.75, 0.0), (4.1, 0.15)))
g("e", 3.8, L((0.15, 2.05), (3.7, 2.15)), D(arc(1.95, 2.0, 1.8, 2.0, 5, 318)))
g("f", 2.7, S((2.6, 6.7), (1.8, 7.1), (1.1, 6.5), (1.0, 5.0), (1.0, 0.0)), L((-0.3, 4.0), (2.4, 4.0)))
g("g", 4.1, D(arc(1.8, 2.0, 1.7, 2.0, 50, 405)),
  S((3.5, 4.0), (3.5, -0.6), (2.9, -2.0), (1.6, -2.6), (0.35, -2.1)))
g("h", 3.8, L((0.0, 7.0), (0.0, 0.0)), S((0.0, 2.9), (0.75, 3.85), (1.8, 4.0), (2.9, 3.3), (3.2, 2.0), (3.2, 0.0)))
g("i", 0.9, L((0.4, 4.0), (0.4, 0.0)), dot(0.4, 5.6))
g("j", 1.6, S((0.9, 4.0), (0.9, -1.2), (0.5, -2.3), (-0.2, -2.6)), dot(0.9, 5.6))
g("k", 3.4, L((0.0, 7.0), (0.0, 0.0)), L((3.0, 4.0), (0.1, 1.9)), L((1.1, 2.7), (3.2, 0.0)))
g("l", 1.3, S((0.4, 7.0), (0.4, 0.9), (0.9, 0.0)))
g("m", 5.6, L((0.0, 4.0), (0.0, 0.0)), S((0.0, 2.6), (0.55, 3.7), (1.45, 4.0), (2.15, 3.3), (2.25, 0.0)),
  S((2.25, 2.7), (2.8, 3.75), (3.75, 4.0), (4.45, 3.3), (4.55, 0.0)))
g("n", 3.8, L((0.0, 4.0), (0.0, 0.0)), S((0.0, 2.6), (0.65, 3.75), (1.7, 4.0), (2.85, 3.3), (3.1, 0.0)))
g("o", 4.0, D(arc(1.95, 2.0, 1.85, 2.0, 85, 450)))
g("p", 4.0, L((0.0, 4.0), (0.0, -2.6)), D(arc(1.95, 2.0, 1.85, 2.0, 168, -170)))
g("q", 4.3, D(arc(1.8, 2.0, 1.75, 2.0, 50, 405)), L((3.6, 4.0), (3.6, -2.6), (4.0, -2.4)))
g("r", 2.8, L((0.0, 4.0), (0.0, 0.0)), S((0.0, 2.4), (0.5, 3.5), (1.4, 4.0), (2.3, 3.7)))
g("s", 3.5, S((3.0, 3.55), (2.2, 4.05), (1.1, 3.95), (0.5, 3.25), (0.95, 2.4), (2.0, 1.9), (2.95, 1.3), (3.05, 0.6),
              (2.3, 0.0), (1.15, 0.0), (0.25, 0.65)))
g("t", 2.8, S((1.05, 6.2), (1.05, 1.0), (1.5, 0.1), (2.2, 0.15)), L((0.0, 4.0), (2.5, 4.0)))
g("u", 3.8, S((0.0, 4.0), (0.0, 1.4), (0.7, 0.1), (1.9, 0.0), (3.1, 1.1)), L((3.35, 4.0), (3.35, 0.0), (3.7, 0.12)))
g("v", 3.7, L((0.0, 4.0), (1.8, 0.1), (3.6, 4.0)))
g("w", 5.0, L((0.0, 4.0), (1.15, 0.1), (2.3, 3.3), (3.45, 0.1), (4.6, 4.0)))
g("x", 3.6, L((0.0, 4.0), (3.4, 0.0)), L((3.4, 4.0), (0.0, 0.0)))
g("y", 3.8, L((0.0, 4.0), (1.7, 0.3)), S((3.5, 4.0), (1.5, -1.6), (0.9, -2.4), (0.2, -2.6)))
g("z", 3.7, L((0.0, 4.0), (3.3, 4.0), (0.1, 0.0), (3.5, 0.0)))

# ------------------------------------------------------------------ uppercase
g("A", 4.8, L((0.0, 0.0), (2.3, CAP), (4.6, 0.0)), L((0.85, 2.3), (3.75, 2.3)))
g("B", 4.0, L((0.0, 0.0), (0.0, CAP)),
  S((0.0, 6.5), (2.2, 6.6), (3.2, 5.8), (3.1, 4.6), (2.1, 3.45), (0.0, 3.35)),
  S((0.0, 3.35), (2.4, 3.3), (3.5, 2.5), (3.5, 1.2), (2.5, 0.1), (0.0, 0.0)))
g("C", 4.5, D(arc(2.4, 3.3, 2.2, 3.3, 42, 318)))
g("D", 4.4, L((0.0, 0.0), (0.0, CAP)), S((0.0, 6.5), (1.9, 6.6), (3.5, 5.3), (3.9, 3.3), (3.5, 1.3), (1.9, 0.05), (0.0, 0.0)))
g("E", 3.8, L((3.6, CAP), (0.0, CAP), (0.0, 0.0), (3.6, 0.0)), L((0.0, 3.4), (2.8, 3.4)))
g("F", 3.6, L((3.5, CAP), (0.0, CAP), (0.0, 0.0)), L((0.0, 3.5), (2.7, 3.5)))
g("G", 4.8, D(arc(2.45, 3.3, 2.25, 3.3, 45, 352)), L((4.6, 3.1), (2.7, 2.9)))
g("H", 4.2, L((0.0, 0.0), (0.0, CAP)), L((4.0, 0.0), (4.0, CAP)), L((0.0, 3.4), (4.0, 3.4)))
g("I", 1.2, L((0.5, CAP), (0.5, 0.0)))
g("J", 3.2, S((2.4, CAP), (2.4, 1.4), (1.8, 0.2), (0.9, 0.0), (0.1, 0.7)))
g("K", 4.0, L((0.0, 0.0), (0.0, CAP)), L((3.8, CAP), (0.1, 3.3), (3.9, 0.0)))
g("L", 3.4, L((0.0, CAP), (0.0, 0.0), (3.3, 0.0)))
g("M", 5.4, L((0.0, 0.0), (0.0, CAP), (2.6, 2.3), (5.2, CAP), (5.2, 0.0)))
g("N", 4.4, L((0.0, 0.0), (0.0, CAP), (4.2, 0.0), (4.2, CAP)))
g("O", 5.0, D(arc(2.5, 3.3, 2.4, 3.3, 90, 455)))
g("P", 3.9, L((0.0, 0.0), (0.0, CAP)), S((0.0, 6.5), (2.2, 6.6), (3.4, 5.6), (3.2, 4.2), (2.0, 3.35), (0.0, 3.3)))
g("Q", 5.0, D(arc(2.5, 3.3, 2.4, 3.3, 90, 455)), L((3.1, 1.6), (4.8, -0.5)))
g("R", 4.1, L((0.0, 0.0), (0.0, CAP)), S((0.0, 6.5), (2.2, 6.6), (3.4, 5.6), (3.2, 4.2), (2.0, 3.35), (0.0, 3.3)),
  L((1.7, 3.3), (3.8, 0.0)))
g("S", 4.0, S((3.65, 5.8), (2.6, 6.6), (1.2, 6.5), (0.4, 5.5), (0.8, 4.3), (2.2, 3.5), (3.4, 2.6), (3.6, 1.3),
              (2.6, 0.1), (1.2, 0.0), (0.2, 0.9)))
g("T", 4.0, L((0.0, CAP), (4.0, CAP)), L((2.0, CAP), (2.0, 0.0)))
g("U", 4.2, S((0.0, CAP), (0.0, 2.2), (0.9, 0.25), (2.1, 0.0), (3.3, 0.5), (3.95, 2.0), (3.95, CAP)))
g("V", 4.4, L((0.0, CAP), (2.2, 0.0), (4.4, CAP)))
g("W", 6.0, L((0.0, CAP), (1.5, 0.0), (3.0, 5.0), (4.5, 0.0), (6.0, CAP)))
g("X", 4.2, L((0.0, CAP), (4.1, 0.0)), L((4.1, CAP), (0.0, 0.0)))
g("Y", 4.2, L((0.0, CAP), (2.1, 3.4), (4.2, CAP)), L((2.1, 3.4), (2.1, 0.0)))
g("Z", 4.2, L((0.2, CAP), (3.9, CAP), (0.0, 0.0), (4.2, 0.0)))

# ------------------------------------------------------------------ digits
g("0", 3.8, D(arc(1.85, 3.3, 1.75, 3.3, 90, 455)))
g("1", 2.2, L((0.15, 5.3), (1.55, CAP), (1.55, 0.0)))
g("2", 3.8, S((0.1, 5.2), (0.5, 6.2), (1.75, 6.6), (3.0, 6.0), (3.2, 4.8), (2.4, 3.5), (0.2, 0.2)), L((0.2, 0.1), (3.6, 0.0)))
g("3", 3.8, S((0.2, 5.9), (1.3, 6.6), (2.8, 6.2), (3.0, 5.0), (2.0, 3.9), (1.2, 3.65)),
  S((1.2, 3.65), (2.9, 3.1), (3.5, 1.8), (2.8, 0.4), (1.5, 0.0), (0.2, 0.6)))
g("4", 4.0, L((2.9, 0.0), (2.9, CAP), (0.0, 2.1), (3.9, 2.1)))
g("5", 3.8, L((3.3, CAP), (0.5, CAP), (0.3, 3.8)), S((0.3, 3.8), (1.6, 4.2), (3.0, 3.6), (3.4, 2.2), (2.8, 0.6), (1.5, 0.0), (0.2, 0.6)))
g("6", 3.8, S((3.0, 6.2), (1.8, 6.6), (0.6, 5.4), (0.1, 3.0), (0.5, 1.0), (1.6, 0.0), (2.8, 0.7), (3.1, 2.2), (2.4, 3.5), (1.2, 3.6), (0.2, 2.6)))
g("7", 3.7, L((0.0, CAP), (3.5, CAP), (1.3, 0.0)))
g("8", 3.8, S((1.85, 3.4), (0.6, 4.2), (0.5, 5.5), (1.85, 6.6), (3.1, 5.5), (3.0, 4.2), (1.85, 3.4), (0.4, 2.4),
              (0.1, 1.2), (1.0, 0.1), (1.9, 0.0), (3.0, 0.6), (3.5, 1.6), (3.1, 2.6), (1.85, 3.4)))
g("9", 3.8, S((0.6, 0.4), (1.8, 0.0), (3.0, 1.2), (3.5, 3.6), (3.0, 5.6), (1.9, 6.6), (0.8, 6.0), (0.4, 4.4), (1.0, 3.2), (2.3, 3.1), (3.4, 4.0)))

# ------------------------------------------------------------------ punctuation / symbols
g(".", 0.9, dot(0.4, 0.3, 0.3))
g(",", 1.0, S((0.45, 0.4), (0.4, -0.3), (0.0, -1.0)))
g("!", 1.0, L((0.4, CAP), (0.4, 1.9)), dot(0.4, 0.3, 0.3))
g("?", 3.0, S((0.0, 5.3), (0.5, 6.3), (1.6, 6.6), (2.7, 6.0), (2.8, 4.9), (1.8, 3.9), (1.4, 2.9), (1.4, 2.0)), dot(1.4, 0.3, 0.3))
g(":", 1.0, dot(0.4, 0.3, 0.28), dot(0.4, 3.4, 0.28))
g(";", 1.0, dot(0.4, 3.4, 0.28), S((0.45, 0.4), (0.4, -0.3), (0.0, -1.0)))
g("-", 2.4, L((0.0, 2.7), (2.2, 2.7)))
g("_", 3.0, L((0.0, -0.4), (3.0, -0.4)))
g("=", 3.0, L((0.0, 3.8), (2.8, 3.8)), L((0.0, 2.0), (2.8, 2.0)))
g("+", 3.0, L((0.0, 3.0), (2.8, 3.0)), L((1.4, 1.6), (1.4, 4.4)))
g("*", 2.4, L((1.2, 4.0), (1.2, 6.2)), L((0.2, 4.6), (2.2, 5.6)), L((0.2, 5.6), (2.2, 4.6)))
g("/", 2.4, L((0.0, -0.5), (2.2, 6.9)))
g("\\", 2.4, L((0.0, 6.9), (2.2, -0.5)))
g("|", 0.9, L((0.4, 7.0), (0.4, -1.5)))
g("'", 0.9, L((0.4, CAP), (0.3, 5.0)))
g('"', 1.9, L((0.4, CAP), (0.3, 5.0)), L((1.4, CAP), (1.3, 5.0)))
g("(", 1.8, S((1.5, 7.2), (0.5, 5.2), (0.2, 2.5), (0.6, 0.0), (1.5, -1.8)))
g(")", 1.8, S((0.3, 7.2), (1.3, 5.2), (1.6, 2.5), (1.2, 0.0), (0.3, -1.8)))
g("[", 1.6, L((1.3, 7.0), (0.2, 7.0), (0.2, -1.6), (1.3, -1.6)))
g("]", 1.6, L((0.3, 7.0), (1.4, 7.0), (1.4, -1.6), (0.3, -1.6)))
g("{", 1.8, S((1.5, 7.2), (0.7, 6.4), (0.9, 3.9), (0.1, 2.8), (0.9, 1.8), (0.7, -0.3), (1.5, -1.2)))
g("}", 1.8, S((0.3, 7.2), (1.1, 6.4), (0.9, 3.9), (1.7, 2.8), (0.9, 1.8), (1.1, -0.3), (0.3, -1.2)))
g("<", 3.0, L((2.8, 4.8), (0.2, 3.0), (2.8, 1.2)))
g(">", 3.0, L((0.2, 4.8), (2.8, 3.0), (0.2, 1.2)))
g("~", 3.4, S((0.0, 2.9), (0.8, 3.7), (1.7, 3.0), (2.6, 2.3), (3.3, 3.1)))
g("#", 4.4, L((1.4, 0.4), (1.9, 6.2)), L((3.0, 0.4), (3.5, 6.2)), L((0.2, 2.0), (4.2, 2.0)), L((0.1, 4.4), (4.1, 4.4)))
g("$", 3.8, S((3.0, 5.4), (2.0, 6.2), (0.8, 5.6), (0.8, 4.4), (2.0, 3.4), (3.2, 2.4), (3.1, 1.0), (1.8, 0.4), (0.5, 1.0)),
  L((1.9, 7.0), (1.9, -0.6)))
g("%", 5.2, D(arc(1.0, 5.4, 0.9, 1.0, 0, 360, 30)), L((4.2, CAP), (0.9, 0.0)), D(arc(4.1, 1.2, 0.9, 1.0, 0, 360, 30)))
g("&", 4.6, S((4.2, 0.0), (1.0, 3.8), (0.9, 5.6), (1.9, 6.6), (2.9, 5.6), (2.7, 4.4), (0.5, 2.3), (0.3, 1.0), (1.1, 0.0),
              (2.2, 0.1), (3.5, 1.7), (4.1, 3.0)))
g("@", 5.6, D(arc(2.8, 2.8, 2.7, 3.2, 20, 380, 20)), D(arc(2.7, 2.7, 1.0, 1.1, 20, 380, 30)), L((3.7, 3.7), (3.7, 1.7)))
g("^", 3.0, L((0.2, 4.2), (1.5, 6.4), (2.8, 4.2)))
g("%", 5.2, D(arc(1.0, 5.4, 0.9, 1.0, 0, 360, 30)), L((4.2, CAP), (0.9, 0.0)), D(arc(4.1, 1.2, 0.9, 1.0, 0, 360, 30)))

_ALIAS = {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "−": "-",
          "…": "...", "×": "x", "→": "->", " ": " ", "≈": "~", "·": ".", "•": "-"}


def normalize(text):
    out = []
    for ch in text:
        if ch in _ALIAS:
            out.append(_ALIAS[ch])
        elif ch in G or ch in " \n":
            out.append(ch)
        else:
            d = unicodedata.normalize("NFKD", ch)
            base = "".join(c for c in d if not unicodedata.combining(c))
            out.append(base if base and all(c in G or c == " " for c in base) else "?")
    return "".join(out)


def catmull(P, n=9):
    P = np.asarray(P, float)
    if len(P) < 3:
        return P
    Q = np.vstack([P[0], P, P[-1]])
    out = []
    for i in range(1, len(Q) - 2):
        p0, p1, p2, p3 = Q[i - 1], Q[i], Q[i + 1], Q[i + 2]
        for t in np.linspace(0, 1, n, endpoint=False):
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(Q[-2])
    return np.array(out)


def glyph_strokes(ch):
    w, strokes = G.get(ch, G["?"])
    res = []
    for kind, pts in strokes:
        P = np.asarray(pts, float)
        res.append(catmull(P) if kind == "S" else P)
    return w, res


def advance(ch):
    """advance width incl. tracking; capitals and digits get a little extra air so they don't touch."""
    if ch == " ":
        return SPACE
    return G.get(ch, G["?"])[0] + TRACK + (0.5 if ch.isupper() else 0.15 if ch.isdigit() else 0.0)


def text_width_units(line):
    line = normalize(line)
    w = sum(advance(ch) for ch in line)
    return max(w - TRACK, 0.0)


def unit_px(size):
    """glyph unit -> px so that cap height = 0.72 * size (matches the reference's small marker text)."""
    return 0.72 * size / CAP


def measure(text, size):
    """(width, height) in px of a (multi-line) text block."""
    lines = text.split("\n")
    u = unit_px(size)
    return max(text_width_units(l) for l in lines) * u, len(lines) * size * 1.15


def pen_width(size, bold=False):
    return max(3.0, size * (0.125 if bold else 0.082))


def layout_line(line, x_left, baseline, size, rng):
    """-> list of (strokes_px [np arrays in pen order]) for one line, plus line width px."""
    u = unit_px(size)
    line = normalize(line)
    pen_x = 0.0
    out = []
    for ch in line:
        if ch == " ":
            pen_x += advance(" ")
            continue
        w, strokes = glyph_strokes(ch)
        rot = rng.uniform(-0.035, 0.035)
        sc = rng.uniform(0.965, 1.035)
        dy = rng.uniform(-0.16, 0.16)
        dx = rng.uniform(-0.05, 0.05)
        cr, sr = math.cos(rot), math.sin(rot)
        for P in strokes:
            X = (P[:, 0] - w / 2) * sc
            Y = P[:, 1] * sc
            Xr = X * cr - Y * sr + w / 2 + SLANT * Y
            Yr = X * sr + Y * cr + dy
            px = x_left + (pen_x + Xr + dx) * u
            py = baseline - Yr * u
            out.append(np.c_[px, py])
        pen_x += advance(ch)
    return out, max(pen_x - TRACK, 0.0) * u


def write(text, x, y, size, anchor="c", seed=0, bold=False):
    """Layout a text block centred (anchor c) / left / right on (x,y).
    Returns (strokes [(pts, chars_weight)], bbox, pen_width, n_chars)."""
    lines = text.split("\n")
    lh = size * 1.15
    H = len(lines) * lh
    cap = 0.72 * size
    rng = random.Random(seed * 7919 + len(text))
    strokes, bbs, nchars = [], [], 0
    for i, line in enumerate(lines):
        wpx = text_width_units(line) * unit_px(size)
        x0 = x if anchor == "l" else (x - wpx if anchor == "r" else x - wpx / 2)
        center = y - H / 2 + i * lh + lh / 2
        baseline = center + cap / 2
        sp, _ = layout_line(line, x0, baseline, size, rng)
        strokes.extend(sp)
        bbs.append([x0, baseline - cap - 0.35 * size, x0 + wpx, baseline + 0.42 * size])
        nchars += len([c for c in line if c != " "]) + 0.4 * line.count(" ")
    bb = [min(b[0] for b in bbs), min(b[1] for b in bbs), max(b[2] for b in bbs), max(b[3] for b in bbs)]
    return strokes, bb, pen_width(size, bold), nchars
