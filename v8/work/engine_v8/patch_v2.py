"""Apply the v2 changes to the COPIED engine (cm_render.py in this folder). The skill folder is not touched.

v2 changes
  1. auto camera (landscape): per scene, a slow push-in onto the whole diagram drawn so far
     (fits the frame at rest, so nothing is cut off) plus a slow drift in; zooms in on sparse canvases.
  2. portrait camera (1080x1920): fills the frame with the 16:9 page (window = full height);
     the window follows the pen horizontally, so the frame is never letterboxed.
  3. no blank gap: the previous canvas stays on screen until the new canvas's first element is drawn.
  4. cutaways get a slow Ken Burns push-in and a slight parallax drift; in portrait the cutaway sits
     over a blurred copy of itself (no black bands).
"""
import sys
from pathlib import Path

path = Path(sys.argv[1])
src = path.read_text(encoding="utf-8")


def rep(old, new, count=1):
    global src
    n = src.count(old)
    assert n == count, "expected %d match(es), found %d for: %r" % (count, n, old[:90])
    src = src.replace(old, new)


# imports
rep("from PIL import Image, ImageDraw, ImageFont\n",
    "from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance\n")

# v2 constants
rep("CAM_FILL = 0.90   # the composition may use at most 90% of the frame in each direction\n",
    "CAM_FILL = 0.90   # the composition may use at most 90% of the frame in each direction\n"
    "AUTO_FILL = 0.84  # v2: the whole diagram so far fills 84% of the frame at rest (drift to 90%)\n"
    "AUTO_ZMAX = 1.5   # v2: sparse canvases zoom in (no mostly-empty frames)\n"
    "AUTO_DRIFT = 1.07  # v2: slow push-in per scene\n"
    "KB_ZOOM = 0.10    # v2: cutaway Ken Burns push-in (fraction)\n"
    "KB_PAN = 0.012    # v2: cutaway parallax drift (fraction of frame width)\n")

# Timeline takes the output mode
rep("    def __init__(self, sb, base_dir=\".\", timed=True, warn=None):\n        self.warnings = []\n",
    "    def __init__(self, sb, base_dir=\".\", timed=True, warn=None, size=(1280, 720)):\n"
    "        self.warnings = []\n"
    "        self.size = size\n"
    "        self.mode = \"portrait\" if size[1] > size[0] else \"landscape\"\n")

# after scheduling: v2 camera (replaces storyboard camera keyframes) + first-element times
rep("        self._schedule()\n        self._camera()\n\n    # -------- timing\n",
    "        self._schedule()\n"
    "        self.first_t = {}\n"
    "        for ep, lst in self.by_epoch.items():\n"
    "            if lst:\n"
    "                self.first_t[ep] = min(e.t for e in lst)\n"
    "        self.moves = {}\n"
    "        if self.timed:\n"
    "            if self.mode == \"portrait\":\n"
    "                self._portrait_moves()\n"
    "            else:\n"
    "                self._auto_moves()\n"
    "        self._camera()\n\n    # -------- timing\n")

# v2 camera helpers, inserted before the original _camera
rep("    def _camera(self):\n",
    "    def _auto_moves(self):\n"
    "        \"\"\"v2 landscape camera: per scene, a push-in onto the whole diagram drawn so far, then a slow drift.\"\"\"\n"
    "        for ep, lst in self.by_epoch.items():\n"
    "            for s in self.scenes:\n"
    "                if s[\"epoch\"] != ep:\n"
    "                    continue\n"
    "                si = s[\"i\"]\n"
    "                cum = union([e.bbox for e in lst if e.scene <= si and e.type != \"cutaway\" and e.bbox])\n"
    "                if cum is None:\n"
    "                    continue\n"
    "                cx, cy, z = fit_camera(cum, fill=AUTO_FILL, zmin=0.3, zmax=AUTO_ZMAX)\n"
    "                t0, t1 = s[\"t0\"], s[\"t1\"]\n"
    "                dur = max(0.5, t1 - t0)\n"
    "                self.moves.setdefault(ep, []).append({\"t\": t0 + 0.15, \"to\": [cx, cy], \"zoom\": z, \"ease\": 1.6})\n"
    "                self.moves[ep].append({\"t\": t0 + 0.5 * dur, \"to\": [cx, cy], \"zoom\": z * AUTO_DRIFT,\n"
    "                                       \"ease\": 0.45 * dur})\n"
    "\n"
    "    def _portrait_moves(self):\n"
    "        \"\"\"v2 portrait camera: the window is the full page height and follows the pen horizontally.\"\"\"\n"
    "        W, H = self.size\n"
    "        self.zc = (H / BASE_H) * (BASE_W / W)          # camera zoom so that page height fills the frame\n"
    "        self.win_w = W * BASE_H / H                   # visible page width (world px)\n"
    "        for ep, lst in self.by_epoch.items():\n"
    "            cur = None\n"
    "            for e in sorted(lst, key=lambda x: x.t):\n"
    "                if not e.bbox:\n"
    "                    continue\n"
    "                bx = (e.bbox[0] + e.bbox[2]) / 2\n"
    "                bx = max(self.win_w / 2, min(BASE_W - self.win_w / 2, bx))\n"
    "                if cur is None:\n"
    "                    cur = bx\n"
    "                    self._first_x = getattr(self, \"_first_x\", {})\n"
    "                    self._first_x[ep] = bx\n"
    "                    continue\n"
    "                if abs(bx - cur) > self.win_w * 0.25:\n"
    "                    self.moves.setdefault(ep, []).append({\"t\": e.t - 0.25, \"to\": [bx, BASE_H / 2],\n"
    "                                                          \"zoom\": self.zc, \"ease\": 0.7})\n"
    "                    cur = bx\n"
    "\n"
    "    def _camera(self):\n")

# portrait: default view starts on the first element; landscape: v2 auto fit; keep zoom clamp wide enough
rep("            target = fit_camera(bb, fill=CAM_FILL, zmin=0.3, zmax=1.0)\n",
    "            if self.mode == \"portrait\":\n"
    "                fx = getattr(self, \"_first_x\", {}).get(ep, BASE_W / 2)\n"
    "                target = (fx, BASE_H / 2, self.zc)\n"
    "            else:\n"
    "                target = fit_camera(bb, fill=AUTO_FILL, zmin=0.3, zmax=AUTO_ZMAX)\n")
rep("                    nz = max(0.2, min(3.0, float(k[\"zoom\"]) if k.get(\"zoom\") is not None else target[2]))\n",
    "                    nz = max(0.2, min(4.0, float(k[\"zoom\"]) if k.get(\"zoom\") is not None else target[2]))\n")

# v2: the previous canvas stays up until the new canvas's first element is drawn (no black gap)
rep("    def epoch_at(self, t):\n        ep = 0\n        for s in self.scenes:\n            if s[\"t0\"] <= t + 1e-9:\n                ep = s[\"epoch\"]\n        return ep\n",
    "    def epoch_at(self, t):\n        ep = 0\n        for s in self.scenes:\n            if s[\"t0\"] <= t + 1e-9:\n                ep = s[\"epoch\"]\n"
    "        if ep > 0 and ep in self.first_t and t < self.first_t[ep] - 1e-9:\n"
    "            ep -= 1\n"
    "        return ep\n")

# cutaway: Ken Burns push-in + parallax drift, portrait backdrop; box 0.86 so the zoom stays inside the frame
rep("def draw_cutaway(ctx, c, t, tl):\n"
    "    img = tl.assets.get(c.cut[\"asset\"]) or placeholder(str(c.cut[\"asset\"]))\n"
    "    W, H, ss = ctx.W, ctx.H, ctx.ss\n"
    "    box_w, box_h = W * 0.9, H * 0.9\n"
    "    r = min(box_w / img.width, box_h / img.height)\n"
    "    if c.cut[\"fit\"] == \"cover\":\n"
    "        r = max(W / img.width, H / img.height)\n"
    "    w, h = img.width * r, img.height * r\n"
    "    x0, y0 = (W - w) / 2, (H - h) / 2\n"
    "    im = img.resize((max(2, int(w * ss)), max(2, int(h * ss))), Image.LANCZOS)\n"
    "    ctx.img.paste(im, (int(x0 * ss), int(y0 * ss)))\n",
    "def portrait_backdrop(tl, name, img, W, H, ss):\n"
    "    key = (name, W, H, ss)\n"
    "    cache = tl.__dict__.setdefault(\"_bg_cache\", {})\n"
    "    if key not in cache:\n"
    "        r = max(W / img.width, H / img.height)\n"
    "        big = img.resize((int(img.width * r) + 1, int(img.height * r) + 1), Image.BILINEAR)\n"
    "        x = (big.width - W) // 2\n"
    "        y = (big.height - H) // 2\n"
    "        bg = big.crop((x, y, x + W, y + H)).resize((int(W * ss), int(H * ss)), Image.BILINEAR)\n"
    "        bg = bg.filter(ImageFilter.GaussianBlur(28 * ss))\n"
    "        cache[key] = ImageEnhance.Brightness(bg).enhance(0.6)\n"
    "    return cache[key]\n"
    "\n"
    "\n"
    "def draw_cutaway(ctx, c, t, tl):\n"
    "    img = tl.assets.get(c.cut[\"asset\"]) or placeholder(str(c.cut[\"asset\"]))\n"
    "    W, H, ss = ctx.W, ctx.H, ctx.ss\n"
    "    box_w, box_h = W * 0.86, H * 0.86\n"
    "    r = min(box_w / img.width, box_h / img.height)\n"
    "    if c.cut[\"fit\"] == \"cover\":\n"
    "        r = max(W / img.width, H / img.height)\n"
    "    dur = max(1e-6, c.t_end - c.t)\n"
    "    u = max(0.0, min(1.0, (t - c.t) / dur))\n"
    "    kb = 1.0 + KB_ZOOM * ease(u)                       # slow push-in on the still\n"
    "    r = r * kb\n"
    "    w, h = img.width * r, img.height * r\n"
    "    x0 = (W - w) / 2 + (u - 0.5) * KB_PAN * W           # slight parallax drift\n"
    "    y0 = (H - h) / 2\n"
    "    if W < H:\n"
    "        ctx.img.paste(portrait_backdrop(tl, c.cut[\"asset\"], img, W, H, ss), (0, 0))\n"
    "    im = img.resize((max(2, int(w * ss)), max(2, int(h * ss))), Image.LANCZOS)\n"
    "    ctx.img.paste(im, (int(x0 * ss), int(y0 * ss)))\n")

# descr: the cutaway frame changes with its Ken Burns state, so include it in the frame key
rep("    if c is not None:\n            marks = tuple(1 if (m.get(\"t\") is not None and t >= m[\"t\"] and t < m[\"t\"] + float(m.get(\"hold\", 1.6))) else 0\n"
    "                          for m in c.spec_marks)\n"
    "            return (\"cut\", ci, marks)\n",
    "    if c is not None:\n            marks = tuple(1 if (m.get(\"t\") is not None and t >= m[\"t\"] and t < m[\"t\"] + float(m.get(\"hold\", 1.6))) else 0\n"
    "                          for m in c.spec_marks)\n"
    "            u = round(max(0.0, min(1.0, (t - c.t) / max(1e-6, c.t_end - c.t))), 3)\n"
    "            return (\"cut\", ci, marks, u)\n")

# render: pass the output size to the timeline (mode from the aspect ratio)
rep("def _init(sb, base_dir):\n    global _TL\n    _TL = Timeline(sb, base_dir, timed=True, warn=lambda m: None)\n",
    "def _init(sb, base_dir, size):\n    global _TL\n    _TL = Timeline(sb, base_dir, timed=True, warn=lambda m: None, size=size)\n")
rep("    tl = Timeline(sb, base_dir, timed=True, warn=lambda m: log(\"warn: \" + m))\n    dur = tl.duration\n",
    "    tl = Timeline(sb, base_dir, timed=True, warn=lambda m: log(\"warn: \" + m), size=size)\n    dur = tl.duration\n")
rep("    with Pool(procs, initializer=_init, initargs=(sb, base_dir)) as pool:\n",
    "    with Pool(procs, initializer=_init, initargs=(sb, base_dir, size)) as pool:\n")

path.write_text(src, encoding="utf-8")
print("patched", path)
