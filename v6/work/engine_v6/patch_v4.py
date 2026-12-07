"""v4 camera, applied to the copied v3 engine in this folder (skill folder untouched).

The camera follows the pen: for each new group of drawing (elements drawn within 3 s of each other) it makes a
fast, smooth move (~0.7 s) that is a pan from the side or a tilt from the top/bottom to the group, with a zoom
fitted so the whole group, and every label in it, is fully on screen. Landscape: zoom 0.45-1.5 by group size.
Portrait (1080x1920): the window is 800 px tall in the page, so it can tilt as well as pan, and the frame is
always full (the window stays inside the page). The storyboard is unchanged from v3.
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


NEW_METHODS = '''    def _inside(self, cur, bb, win, margin):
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
                win = (BASE_W / cur[2], BASE_H / cur[2])
                if all(self._inside((cur[0], cur[1]), g.bbox, win, 60) for g in group):
                    continue                      # the whole beat is already on screen: no move
                gcx, gcy, gz = fit_camera(gb, fill=0.8, zmin=0.45, zmax=1.5)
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

'''

rep("    def _camera(self):\n", NEW_METHODS + "    def _camera(self):\n")
# landscape: use the pen-following camera; portrait: the new pen-following camera with tilts
rep("                self._auto_moves()\n", "                self._pen_moves()\n")
rep("                self._portrait_moves()\n", "                self._portrait_pen_moves()\n")
# portrait default view starts on the first drawing, in both axes
rep("                fx = getattr(self, \"_first_x\", {}).get(ep, BASE_W / 2)\n                target = (fx, BASE_H / 2, self.zc)\n",
    "                fx = getattr(self, \"_first_x\", {}).get(ep, BASE_W / 2)\n"
    "                fy = getattr(self, \"_first_y\", {}).get(ep, BASE_H / 2)\n"
    "                target = (fx, fy, self.zc)\n")
# zoom parameter range covers the portrait zoom
rep("min(4.0, float(k[\"zoom\"])", "min(6.0, float(k[\"zoom\"])")

path.write_text(src, encoding="utf-8")
print("patched v4 engine", path)
