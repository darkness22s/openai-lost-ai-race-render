"""Layout v6: storyboard_v5.timed.json -> storyboard_v6.timed.json (v5 kept untouched).

What v6 does
  - every chapter is re-composed on a grid in its own 1920x1080-style frame (local coords), then placed on the
    continuous canvas with a wide gutter, so no other chapter's drawing or screenshot can enter the frame
  - every screenshot is a deliberate card: fully on its chapter's grid, with a grey source/date caption under it
  - circles contain the label they mark, crosses sit beside text, arrows run between labels, underlines sit
    under their text, people icons and dates are aligned to the column they belong to
  - axis ticks are placed at their real dates (v5 had every tick label stacked at the axis start)
  - element times follow the spoken word they illustrate (word times from words_tight.json mapped through
    timemap_v2.json, the same audio as v5); missing beats for spoken lines get a label
Narration audio, script, scene list, chapter order and the camera engine are unchanged (engine_v6 = engine_v5).
Usage: python make_layout_v6.py <project dir>
"""
import copy
import json
import math
import sys
from pathlib import Path

PROJ = Path(sys.argv[1])
ENGINE = PROJ / "work" / "engine_v6"
sys.path.insert(0, str(ENGINE))
import cm_render as cr  # noqa: E402

GAP = 2400            # px between chapters on the continuous canvas (wider than any camera window margin)
CARD_W, CARD_H = 520, 325
CAP_SIZE = 28

SB = json.loads((PROJ / "storyboard_v5.timed.json").read_text(encoding="utf-8"))
OUT = copy.deepcopy(SB)
S = OUT["scenes"]
V5 = SB["scenes"]


# ------------------------------------------------------------------ helpers
def E(si, eid):
    for el in S[si]["elements"]:
        if el.get("id") == eid:
            return el
    raise KeyError((si, eid))


def V(si, eid):
    for el in V5[si]["elements"]:
        if el.get("id") == eid:
            return el
    raise KeyError((si, eid))


def put(si, eid, **kw):
    el = E(si, eid)
    el.update(kw)
    return el


def add(si, spec):
    S[si]["elements"].append(spec)
    return spec


def drop(si, eid):
    S[si]["elements"] = [e for e in S[si]["elements"] if e.get("id") != eid]


def tbb(text, size, x, y, anchor="c"):
    e = cr.build_element({"type": "text", "text": text, "size": size, "x": x, "y": y, "anchor": anchor},
                         0, 0, 0, {}, lambda m: None)
    return e.bbox


def text_at(si, eid, x, y, **kw):
    el = put(si, eid, x=x, y=y, **kw)
    return tbb(el["text"], float(el.get("size", 54)), x, y, el.get("anchor", "c"))


def label_bb(box):
    """bbox of a box's label text."""
    return tbb(box["label"], float(box.get("size", 44)), box["x"] + box["w"] / 2, box["y"] + box["h"] / 2)


def underline(si, eid, bb, gap=10, **kw):
    put(si, eid, x=round(bb[0] - 6, 1), y=round(bb[3] + gap, 1), w=round(bb[2] - bb[0] + 12, 1), **kw)


def ellipse(si, eid, bb, padx=14, pady=10, **kw):
    """Ellipse that fully contains bb (corners inside), so its stroke never crosses the label."""
    cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
    hw, hh = (bb[2] - bb[0]) / 2, (bb[3] - bb[1]) / 2
    rx, ry = hw * math.sqrt(2) + padx, hh * math.sqrt(2) + pady
    put(si, eid, x=round(cx, 1), y=round(cy, 1), rx=round(rx, 1), ry=round(ry, 1), **kw)
    return [cx - rx * 1.05, cy - ry * 1.05, cx + rx * 1.05, cy + ry * 1.05]


def card(si, eid, ptr, cx, cy, caption, t=None, t_ptr=None):
    """Screenshot card at (cx, cy) with its red pointer kept on the same spot of the screenshot and a caption."""
    v = V(si, eid)
    put(si, eid, x=cx, y=cy, w=CARD_W, **({"t": t} if t is not None else {}))
    if ptr:
        vp = V(si, ptr)
        dx, dy = vp["at"][0] - v["x"], vp["at"][1] - v["y"]
        put(si, ptr, at=[round(cx + dx, 1), round(cy + dy, 1)], **({"t": t_ptr} if t_ptr is not None else {}))
    tc = E(si, eid)["t"]
    add(si, {"id": eid + "_cap", "type": "text", "text": caption, "x": cx, "y": cy + CARD_H / 2 + 40,
             "size": CAP_SIZE, "color": "gray", "cue": "source caption", "t": round(tc + 0.1, 2)})
    return [cx - CARD_W / 2, cy - CARD_H / 2, cx + CARD_W / 2, cy + CARD_H / 2 + 60]


def ticks(si, eid, ts):
    ax = E(si, eid)
    for tk, t in zip(ax["ticks"], ts):
        tk["t"] = t
    return ax


def tick_x(ax, t):
    return ax["x"] + t * (ax["w"] - 30)


# ------------------------------------------------------------------ chapter 0: intro hook (scene 0)
kb = text_at(0, "king", 420, 210)
underline(0, "kingu", kb)
mb = text_at(0, "mess", 1500, 210)
underline(0, "messu", mb)
put(0, "logo", x=960, y=490)
wb = text_at(0, "work", 960, 860)
underline(0, "workc", wb)

# ------------------------------------------------------------------ chapter 1: what users feel (scene 1)
put(1, "crowd", x=300, y=485)
put(1, "brk", x=455, y=320, h=330)
add(1, {"id": "rl", "type": "text", "text": "rate limits", "x": 670, "y": 320, "size": 56, "color": "coral",
        "anchor": "l", "cue": "rate limiting", "t": 14.9})
text_at(1, "lz", 670, 430)
put(1, "pz", at=[650, 430], t=16.0)
text_at(1, "ui", 670, 540, t=17.75)
text_at(1, "wr", 670, 650, t=21.5)
card(1, "ev_cutF", "ev_cutF_p0", 1480, 330, "OpenAI Community, Aug 14, 2026", t=14.45, t_ptr=15.2)
ab = text_at(1, "ant", 560, 830, t=24.6)
underline(1, "antu", ab, t=25.2)
put(1, "oai", x=1315, y=760, w=330, h=110, t=26.9)
text_at(1, "sq", 1480, 950, t=28.3)

# ------------------------------------------------------------------ chapter 2: title + chain (scene 2)
text_at(2, "tt1", 960, 300)
text_at(2, "tt2", 960, 440)
for k, (bid, aid) in enumerate((("r1", "a1"), ("r2", "a2"), ("r3", "a3"), ("r4", None))):
    x0 = 290 + k * 360
    put(2, bid, x=x0, y=640, w=260, h=120)
    if aid:
        put(2, aid, **{"from": [x0 + 272, 700], "to": [x0 + 350, 700]})
put(2, "r1", label="missteps", t=33.4)
put(2, "a1", t=34.05)
put(2, "r2", t=34.15)
put(2, "r3", t=35.3)

# ------------------------------------------------------------------ chapter 3: reliance on resets (scenes 3-5)
ax1 = put(3, "ax1", x=200, y=720, w=1440)
ticks(3, "ax1", [0.0, 1 / 3, 2 / 3, 1.0])
xs = [tick_x(ax1, t) for t in (0.0, 1 / 3, 2 / 3, 1.0)]
put(3, "cs", pts=[[xs[0], 380], [xs[0] + 330, 352], [xs[1] + 190, 334], [xs[2] + 70, 320], [xs[3], 306]])
text_at(3, "ls", 520, 260)
text_at(3, "lfeb", 210, 560, size=50)
for (dot, lab), x in zip((("dapr", "lapr"), ("djun", "ljun"), ("daug", "laug")), xs[1:]):
    sc = 4
    put(sc, dot, x=round(x, 1), y=720)
    text_at(sc, lab, round(x, 1), 655)
put(4, "dapr", t=58.4)
put(4, "lapr", t=58.45)
put(4, "more", **{"from": [xs[1] + 70, 585], "to": [xs[3] - 60, 585]}, t=63.8)
put(4, "more", bend=0)
text_at(4, "moret", (xs[1] + xs[3]) / 2, 518, t=64.3)
card(4, "ev_cutApr", "ev_cutApr_p0", 1990, 430, "OpenAI Community: reset announcement", t=54.8, t_ptr=55.8)
put(5, "bA", x=400, y=870, w=420, h=100, t=71.4)
put(5, "aAB", **{"from": [832, 920], "to": [1278, 920]}, t=75.3)
text_at(5, "lArt", 1055, 858, text="artificial standard", size=42, t=76.0)
put(5, "bB", x=1290, y=870, w=420, h=100, t=81.1)
put(5, "xb", x=1790, y=920, size=70, t=87.0)

# ------------------------------------------------------------------ chapter 4: September compute shortage (scene 6)
ax2 = put(6, "ax2", x=160, y=760, w=1440)
ticks(6, "ax2", [0.0, 0.5, 1.0])
sx = round(tick_x(ax2, 0.5), 1)
put(6, "dsep", x=sx, y=760, t=90.5)
for sid, x in (("srv1", sx - 400), ("srv2", sx), ("cpu", sx + 400)):
    put(6, sid, x=round(x, 1), y=470)
vc = V(6, "crk")
put(6, "crk", pts=[[round(p[0] - V(6, "srv2")["x"] + sx, 1), p[1]] for p in vc["pts"]])
put(6, "srv1", t=91.4)
put(6, "srv2", t=91.5)
cb = text_at(6, "ctext", sx, 300, t=95.7)
put(6, "pct", at=[sx, round(cb[1] - 10, 1)], t=96.0)
put(6, "cpu", t=96.05)
card(6, "ev_cutPro", "ev_cutPro_p0", 2010, 470, "TechCrunch, Sep 10, 2026", t=96.6, t_ptr=96.8)
hb = text_at(6, "rhalt", sx, 905, t=99.6)
put(6, "rhx", x=round(hb[2] + 70, 1), y=905, t=100.0)

# ------------------------------------------------------------------ chapter 5: limits nerfed (scene 7)
put(7, "bef", x=560, y=300, w=560, h=120)
put(7, "dn1", **{"from": [840, 434], "to": [840, 526]})
put(7, "aft", x=560, y=540, w=560, h=120)
put(7, "ppl", x=300, y=480)
card(7, "ev_cutLim", "ev_cutLim_p0", 1500, 330, "OpenAI Community, Jul 21, 2026", t=103.5, t_ptr=103.7)
add(7, {"id": "pgen", "type": "pointer", "at": [840, 288], "dir": "down", "hold": 1.6, "cue": "so generous",
        "t": 113.8})
text_at(7, "half", 1500, 625)
text_at(7, "scam", 1500, 780, t=118.6)
text_at(7, "trust", 840, 780, t=120.1)

# ------------------------------------------------------------------ chapter 6: Anthropic and Opus 5.5 (scenes 8-9)
text_at(8, "cs0", 440, 200)
bo = put(8, "bOA", x=230, y=300, w=420, h=150, t=128.6)
lo = label_bb(bo)
put(8, "xOA", x=round(max(lo[2] + 50, 230 + 420 - 62), 1), y=375, size=60, t=129.4)
put(8, "bAN", x=1030, y=300, w=420, h=150, t=130.3)
put(8, "pAN", at=[1012, 375], t=130.8)
put(8, "arO", **{"from": [1240, 462], "to": [1240, 528]}, t=132.3)
ob = text_at(8, "opus", 1240, 618, size=70, t=132.6)
oe = ellipse(8, "oc", ob, t=133.9)
db = text_at(8, "dat", 1240, round(oe[3] + 48, 1), t=134.3)
cx6 = round(max(oe[2], 1450) + 110 + CARD_W / 2, 1)
cb6 = card(9, "ev_cutOp", "ev_cutOp_p0", cx6, 380, "TechCrunch, Sep 22, 2026", t=134.7, t_ptr=141.4)
P = cb6[2] + 980                  # UX panel centre (clear of the card's frame)
ub = text_at(9, "ux", P, 240, t=143.5)
ue = ellipse(9, "uxc", ub, t=144.1)
text_at(9, "nat", P, round(ue[3] + 55, 1), t=146.3)
rb = text_at(9, "rel", P - 270, 640, t=154.7)
clb = text_at(9, "colab", P + 270, 640, t=153.4)
put(9, "arC", **{"from": [round(rb[2] + 24, 1), 640], "to": [round(clb[0] - 24, 1), 640]}, t=155.5)
put(9, "crowd2", x=P - 270, y=845)
vb = text_at(9, "vow", P + 270, 845, t=156.7)
ve = ellipse(9, "vowc", vb, t=160.0)
put(9, "mig", **{"from": [round(P - 270 + 140, 1), 845], "to": [round(ve[0] - 22, 1), 845]}, t=158.1)

# ------------------------------------------------------------------ chapter 7: DevDay and side quests (scenes 10-12)
anb = text_at(10, "anth", 400, 200)
underline(10, "domu", anb)
axD = put(10, "axD", x=160, y=800, w=1440, t=166.6)
ticks(10, "axD", [0.0, 1.0])
xdd = round(tick_x(axD, 28 / 61), 1)    # Sep 29 between Sep 1 and Nov 1
xdu = round(tick_x(axD, 50 / 61), 1)    # Oct 21
put(10, "dDD", x=xdd, y=800, t=166.8)
text_at(10, "lDD", xdd, 725, t=166.9)
add(10, {"id": "sky", "type": "text", "text": "sky-high hopes", "x": xdd, "y": 400, "size": 56, "color": "yellow",
         "cue": "sky high", "t": 171.2})
card(10, "ev_cutDD", "ev_cutDD_p0", 2010, 330, "OpenAI Community, Sep 29, 2026", t=168.0, t_ptr=168.2)
text_at(11, "und", xdd, 552, t=177.0)
dtb = text_at(11, "dots", xdd, 905, t=179.2)
text_at(11, "lt", round(dtb[2] + 40, 1), 905, anchor="l", size=56, t=180.9)
put(11, "dDuet", x=xdu, y=800, t=183.6)
text_at(11, "lDuet", xdu, 725, t=183.7)
card(11, "ev_cutDuet", "ev_cutDuet_p0", 2010, 735, "claude.com, Oct 21, 2026", t=184.3, t_ptr=184.5)
L, R = 2950, 3550                       # side-quest flowchart columns (clear of the card column)
text_at(11, "sideq", (L + R) / 2, 185, t=190.9)
put(12, "bCod", x=L - 190, y=280, w=380, h=130, t=193.9)
put(12, "arCC", **{"from": [L + 205, 345], "to": [R - 205, 345]}, t=196.5)
put(12, "bChat", x=R - 190, y=280, w=380, h=130, t=197.1)
card(12, "ev_cutCM", "ev_cutCM_p0", 4260, 420, "The New Stack, Jul 9, 2026", t=196.4, t_ptr=196.6)
add(12, {"id": "blogs", "type": "text", "text": "public Blogs", "x": R, "y": 490, "size": 46, "color": "white",
         "cue": "public blogs", "t": 199.0})
add(12, {"id": "sci", "type": "text", "text": "GPT for Science", "x": R, "y": 580, "size": 46, "color": "white",
         "cue": "GPT for Science", "t": 201.7})
dzb = tbb("dozens more features", 46, R, 670)
add(12, {"id": "dozen", "type": "text", "text": "dozens more features", "x": R, "y": 670, "size": 46,
         "color": "white", "cue": "dozens of secondary features", "t": 203.1})
put(12, "ptrC", at=[round(dzb[2] + 14, 1), 670], dir="left", t=204.1)
text_at(12, "bloat", L, 530)
text_at(12, "dirm", L, 665, t=210.1)

# ------------------------------------------------------------------ chapter 8: Sol/Astra timeline (scene 13)
ax5 = put(13, "ax5", x=240, y=700, w=1440)
ticks(13, "ax5", [0.0, 26 / 75, 1.0])   # Sep 3, Sep 29, Nov 17
x61, x62 = round(tick_x(ax5, 26 / 75), 1), round(tick_x(ax5, 1.0), 1)
put(13, "d61", x=x61, y=700, t=217.3)
l61 = text_at(13, "l61", x61, 615, t=217.1)
put(13, "d62", x=x62, y=700, t=219.2)
text_at(13, "l62", x62 + 20, 615, t=219.1)
sb_ = text_at(13, "sev", x61, 300)
underline(13, "sevu", sb_)
put(13, "psev", at=[x61, round(sb_[3] + 32, 1)], dir="up", t=223.7)

# ------------------------------------------------------------------ chapter 9: behaviour issues (scene 14)
text_at(14, "stat", 980, 280, t=226.3)
rfb = text_at(14, "ref", 440, 640, t=229.7)
lzb = text_at(14, "lazy", 980, 640, t=232.2)
put(14, "plz", at=[980, round(lzb[1] - 10, 1)], t=232.25)
skb = text_at(14, "skip", 1520, 640, t=233.0)
card(14, "ev_cutG", "ev_cutG_p0", round(skb[2] + 120 + CARD_W / 2, 1), 450, "The New Stack, Nov 17, 2026",
     t=233.7, t_ptr=233.9)
hlb = text_at(14, "hall", 980, 840, t=235.0)
put(14, "hx", x=round(hlb[2] + 75, 1), y=840, size=70, t=236.4)

# ------------------------------------------------------------------ chapter 10: workflow flipped (scene 15)
gb = put(15, "gptB", x=160, y=440, w=400, h=140, t=245.2)
put(15, "gx", x=160 + 400 - 58, y=510, size=70, t=246.3)
ob2 = put(15, "opB", x=860, y=440, w=400, h=140, t=248.9)
oe2 = ellipse(15, "opc", [860, 440, 1260, 580], padx=14, pady=12, t=260.1)
olb = label_bb(ob2)
put(15, "opu", x=round(olb[0], 1), y=round(olb[3] + 6, 1), w=round(olb[2] - olb[0], 1), t=263.8)
text_at(15, "rel24", round(oe2[2] + 40, 1), 510, anchor="l", t=259.4)
put(15, "arDn", **{"from": [1060, round(oe2[3] + 12, 1)], "to": [1060, round(oe2[3] + 88, 1)]}, t=256.1)
put(15, "chk", x=860, y=round(oe2[3] + 100, 1), w=400, h=130, t=256.6)
text_at(15, "flip", 935, 230)

# ------------------------------------------------------------------ chapter 11: conclusion (scenes 16-17)
text_at(16, "dom", 950, 200)
for k, bid in enumerate(("d1", "d2", "d3", "d4")):
    put(16, bid, x=160 + k * 420, y=330 + k * 90, w=320, h=130)
for k, aid in enumerate(("a1", "a2", "a3")):
    x1, y1 = 160 + k * 420, 330 + k * 90
    put(16, aid, **{"from": [x1 + 332, y1 + 65], "to": [x1 + 410, y1 + 90 + 65]})
put(16, "d1", t=271.5)
put(16, "a1", t=272.6)
put(16, "d2", t=273.7)
put(16, "a2", t=274.9)
put(16, "d3", t=275.8)
put(16, "a3", t=277.0)
put(16, "d4", t=277.5)
text_at(16, "eg", 1420 + 160, 830, t=278.6)
PC = 2700
eb = text_at(17, "eng", PC, 300, t=282.9)
ellipse(17, "engc", eb, t=284.6)
wb2 = text_at(17, "win", PC, 520, t=286.2)
underline(17, "wu", wb2, t=286.9)
add(17, {"id": "subs", "type": "box", "x": PC - 160, "y": 640, "w": 320, "h": 100, "label": "Subscribe", "size": 48,
         "color": "white", "label_color": "white", "cue": "subscribe button", "t": 289.1})
text_at(17, "nxt", PC, 840, t=292.3)
text_at(17, "see", PC, 945, t=294.2)

# keep each scene's element list in drawing order
for sc in S:
    sc["elements"].sort(key=lambda e: e.get("t", 0.0))


# ------------------------------------------------------------------ place chapters on the continuous canvas
def shift_el(el, dx, dy):
    for key, d in (("x", dx), ("y", dy)):
        if isinstance(el.get(key), (int, float)):
            el[key] = round(el[key] + d, 1)
    for key in ("from", "to", "at"):
        v = el.get(key)
        if isinstance(v, list) and len(v) == 2:
            el[key] = [round(v[0] + dx, 1), round(v[1] + dy, 1)]
    if isinstance(el.get("pts"), list):
        el["pts"] = [[round(p[0] + dx, 1), round(p[1] + dy, 1)] for p in el["pts"]]


tl = cr.Timeline(OUT, str(PROJ), timed=False, warn=lambda m: None)
epoch_of = {s["i"]: s["epoch"] for s in tl.scenes}
offsets, right = {}, None
for ep in sorted(tl.by_epoch):
    bb = tl.epoch_bbox(ep)
    dx = 0.0 if right is None else right + GAP - bb[0]
    dy = round(540 - (bb[1] + bb[3]) / 2)
    offsets[ep] = (round(dx, 1), dy)
    right = bb[2] + dx
for si, sc in enumerate(S):
    dx, dy = offsets[epoch_of[si]]
    for el in sc["elements"]:
        shift_el(el, dx, dy)

OUT["meta"]["layout"] = ("v6: chapters re-composed on a grid (own frame, wide gutters), labelled screenshot cards, "
                         "marks clear of text, axis ticks at real dates, elements timed to the spoken words")
OUT["meta"]["chapter_offsets_px"] = {str(k): v[0] for k, v in offsets.items()}
(PROJ / "storyboard_v6.timed.json").write_text(json.dumps(OUT, ensure_ascii=False, indent=1), encoding="utf-8")
print("wrote storyboard_v6.timed.json")
