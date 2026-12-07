"""v3 engine: one continuous canvas. Applied to the copied v2 engine in this folder (skill folder untouched).

  1. every chapter stays drawn (no chapter wipe): render and descr iterate all elements, not one canvas
  2. portrait camera clamps to the full world width (chapters are laid out side by side)
  3. RGBA assets (transparent logos) are composited onto black, not onto white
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


# 1) draw all chapters
rep("    def epoch_at(self, t):\n",
    "    def all_list(self):\n"
    "        \"\"\"v3: every drawn element of every chapter, so nothing is wiped between chapters.\"\"\"\n"
    "        if getattr(self, \"_all\", None) is None:\n"
    "            self._all = sorted([e for lst in self.by_epoch.values() for e in lst], key=lambda e: (e.z, e.t, e.idx))\n"
    "        return self._all\n"
    "\n"
    "    def epoch_at(self, t):\n")
rep("        ctx = Ctx(W, H, ss, tl.camera_at(ep, t))\n        for e in tl.by_epoch.get(ep, []):\n",
    "        ctx = Ctx(W, H, ss, tl.camera_at(ep, t))\n        for e in tl.all_list():\n")
rep("        cam = self.camera_at(ep, t)\n        prog = []\n        for e in self.by_epoch.get(ep, []):\n",
    "        cam = self.camera_at(ep, t)\n        prog = []\n        for e in self.all_list():\n")

# 2) portrait camera follows across the whole layout, not only the first 1920 px
rep("        self.zc = (H / BASE_H) * (BASE_W / W)",
    "        self.world_w = max(BASE_W, max([e.bbox[2] for lst in self.by_epoch.values() for e in lst if e.bbox]\n"
    "                                        or [BASE_W])) + 60\n"
    "        self.zc = (H / BASE_H) * (BASE_W / W)")
rep("                bx = max(self.win_w / 2, min(BASE_W - self.win_w / 2, bx))\n",
    "                bx = max(self.win_w / 2, min(self.world_w - self.win_w / 2, bx))\n")

# 3) transparent logos sit on the black canvas (no white box around the wordmark)
rep("                self.assets[k] = Image.open(full).convert(\"RGB\")\n",
    "                im_ = Image.open(full)\n"
    "                if im_.mode in (\"RGBA\", \"LA\", \"P\"):\n"
    "                    im_ = im_.convert(\"RGBA\")\n"
    "                    onblack = Image.new(\"RGBA\", im_.size, (0, 0, 0, 255))\n"
    "                    onblack.alpha_composite(im_)\n"
    "                    im_ = onblack\n"
    "                self.assets[k] = im_.convert(\"RGB\")\n")

path.write_text(src, encoding="utf-8")
print("patched v3 engine", path)
