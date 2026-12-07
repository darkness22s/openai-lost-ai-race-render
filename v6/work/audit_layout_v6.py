"""Geometry audit for a timed storyboard (no rendering).

Reports, per chapter:
  overlap   two labels / boxes / cards / icons closer than 16 px
  mark      an arrow, circle, cross, underline, curve or pointer shaft running through a label or a box border
  bleed     at rest, the camera frame shows drawing from another chapter
  edge      at rest, an element of the chapter is cut by the frame edge
Usage: python audit_layout_v6.py <project dir> <storyboard file> [engine dir]
"""
import json
import sys
from pathlib import Path

import numpy as np

PROJ = Path(sys.argv[1])
SBF = sys.argv[2]
sys.path.insert(0, str(Path(sys.argv[3]) if len(sys.argv) > 3 else PROJ / "work" / "engine_v6"))
import cm_render as cr  # noqa: E402

sb = json.loads((PROJ / SBF).read_text(encoding="utf-8"))
tl = cr.Timeline(sb, str(PROJ), timed=True, warn=lambda m: None)
BOXY = {"text", "box", "image", "icon", "people", "chip", "stack"}
MARKS = {"arrow", "circle", "cross", "underline", "curve", "line", "bracket", "pointer"}
issues = []


def ov(a, b, pad):
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])


def inside(p, bb, m=0):
    return bb[0] - m <= p[0] <= bb[2] + m and bb[1] - m <= p[1] <= bb[3] + m


def label_boxes(e):
    """Text-like rectangles an element owns: text bbox, box label, axis tick labels, card."""
    s = e.spec
    if e.type == "text":
        return [e.bbox]
    if e.type == "box" and s.get("label"):
        return [cr.build_element({"type": "text", "text": s["label"], "size": s.get("size", 44),
                                  "x": s["x"] + s["w"] / 2, "y": s["y"] + s["h"] / 2}, 0, 0, 0, {}, None).bbox]
    if e.type == "image":
        return [e.bbox]
    return []


def border_pts(e):
    s = e.spec
    if e.type != "box":
        return None
    x, y, w, h = s["x"], s["y"], s["w"], s["h"]
    return (x, y, w, h)


def mark_pts(e):
    s = e.spec
    if e.type == "pointer":
        a = np.radians({"right": 0, "down": 90, "left": 180, "up": 270}.get(s.get("dir", "left"), 180))
        tip = np.array(s["at"], float)
        return [tip - np.array([np.cos(a), np.sin(a)]) * d for d in np.linspace(40, 130, 10)]   # shaft only
    pts = []
    for p in e.parts:
        if p.get("k") == "stroke":
            pts.extend(list(p["pts"]))
    if e.type == "arrow":                       # ends may touch what they connect
        pts = pts[2:-2] if len(pts) > 6 else pts
    return pts


for ep, lst in sorted(tl.by_epoch.items()):
    els = [e for e in lst if e.bbox]
    boxy = [e for e in els if e.type in BOXY]
    for i in range(len(boxy)):
        for j in range(i):
            a_, b_ = boxy[i].id, boxy[j].id
            if a_ == b_ + '_cap' or b_ == a_ + '_cap':
                continue                         # a card and its own caption
            if ov(boxy[i].bbox, boxy[j].bbox, 16):
                issues.append((ep, "overlap", boxy[i].id, boxy[j].id))
    for m in [e for e in els if e.type in MARKS]:
        pts = mark_pts(m)
        for o in els:
            if o is m:
                continue
            if m.type == "pointer" and o.type == "image":
                continue                         # pointers on screenshot cards are the point
            for lb in label_boxes(o):
                if any(inside(p, lb, 2) for p in pts):
                    issues.append((ep, "mark", m.id, o.id))
                    break
            bp = border_pts(o)
            if bp and m.type != "pointer":
                x, y, w, h = bp
                near = [p for p in pts if (abs(p[0] - x) < 5 or abs(p[0] - x - w) < 5) and y - 5 <= p[1] <= y + h + 5
                        or (abs(p[1] - y) < 5 or abs(p[1] - y - h) < 5) and x - 5 <= p[0] <= x + w + 5]
                if near:
                    issues.append((ep, "mark-border", m.id, o.id))

# camera: at rest, check the frame
W, H = cr.BASE_W, cr.BASE_H
seen = set()
t = 0.0
prev = None
while t < tl.duration:
    if tl.active_cut(t)[1] is None:
        ep = tl.epoch_at(t)
        cam = tl.camera_at(ep, t)
        if prev is not None and prev[0] == ep and max(abs(cam[i] - prev[1][i]) for i in range(3)) < 1e-3:
            hw, hh = W / cam[2] / 2, H / cam[2] / 2
            win = [cam[0] - hw, cam[1] - hh, cam[0] + hw, cam[1] + hh]
            for e in tl.all_list():
                if not e.bbox or e.t > t:
                    continue
                if e.type == "pointer" and t >= e.t + (e.hold or 0):
                    continue
                if not ov(e.bbox, win, 0):
                    continue
                if e.epoch != ep:
                    key = (ep, "bleed", e.id)
                elif not (win[0] <= e.bbox[0] and e.bbox[2] <= win[2] and win[1] <= e.bbox[1] and e.bbox[3] <= win[3]):
                    key = (ep, "edge", e.id)
                else:
                    continue
                if key not in seen:
                    seen.add(key)
                    issues.append(key + ("t=%.1f" % t,))
        prev = (ep, cam)
    t += 0.1

for i in issues:
    print(*i)
print("total issues:", len(issues))
