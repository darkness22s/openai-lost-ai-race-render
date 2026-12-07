"""v5 camera, applied to the copied v4 engine in this folder (skill folder untouched).

Same pans and tilts as v4. The difference: each move frames the beat being drawn AND the labels drawn earlier
that sit beside it (within 300 px), so a label is never half off the edge of the frame when the camera is on
its neighbour. Zoom still fits what is framed (0.45-1.5 landscape).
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


rep("            for first, group in self._groups(els):\n"
    "                gb = union([g.bbox for g in group])\n"
    "                win = (BASE_W / cur[2], BASE_H / cur[2])\n",
    "            for first, group in self._groups(els):\n"
    "                gb = union([g.bbox for g in group])\n"
    "                # v5: also frame the earlier labels that sit beside this beat (no half-cut neighbours)\n"
    "                nb = [x.bbox for x in els if x.t <= first.t and x.bbox\n"
    "                      and x.bbox[0] < gb[2] + 300 and x.bbox[2] > gb[0] - 300\n"
    "                      and x.bbox[1] < gb[3] + 300 and x.bbox[3] > gb[1] - 300]\n"
    "                gb = union([gb] + nb)\n"
    "                win = (BASE_W / cur[2], BASE_H / cur[2])\n")
rep("                if all(self._inside((cur[0], cur[1]), g.bbox, win, 60) for g in group):\n",
    "                if all(self._inside((cur[0], cur[1]), g.bbox, win, 60) for g in group) and \\\n"
    "                        all(self._inside((cur[0], cur[1]), b, win, 30) for b in nb):\n")

path.write_text(src, encoding="utf-8")
print("patched v5 engine", path)
