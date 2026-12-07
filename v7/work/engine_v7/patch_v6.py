"""v6 camera framing, applied to a copy of the v5 engine (v5 engine untouched). Already applied to cm_render.py here.

Same pans, tilts, timing and easing as v5. One framing rule is added: when a move's frame would cut an
already-drawn label of the same chapter at the frame edge, that label is added to what the move frames (the zoom
widens a little). If that would take the zoom below 0.6, or below 60% of the planned zoom, the v5 framing is kept.
"""
import sys
from pathlib import Path

path = Path(sys.argv[1])
src = path.read_bytes().decode("utf-8")
NL = "\r\n" if "\r\n" in src else "\n"
src = src.replace("\r\n", "\n")

OLD = "                gcx, gcy, gz = fit_camera(gb, fill=0.8, zmin=0.45, zmax=1.5)\n"
NEW = OLD + (
    "                # v6: pull in any earlier label the frame would cut at its edge (only while the zoom stays readable)\n"
    "                g0, z0 = (gb, (gcx, gcy, gz)), gz\n"
    "                for _ in range(6):\n"
    "                    hw, hh = BASE_W / gz / 2, BASE_H / gz / 2\n"
    "                    wb = [gcx - hw, gcy - hh, gcx + hw, gcy + hh]\n"
    "                    cut = [x.bbox for x in els if x.t <= first.t + 3.0 and x.bbox\n"
    "                           and x.bbox[0] < wb[2] and x.bbox[2] > wb[0] and x.bbox[1] < wb[3] and x.bbox[3] > wb[1]\n"
    "                           and not (x.bbox[0] >= wb[0] + 20 and x.bbox[2] <= wb[2] - 20\n"
    "                                    and x.bbox[1] >= wb[1] + 20 and x.bbox[3] <= wb[3] - 20)]\n"
    "                    if not cut:\n"
    "                        break\n"
    "                    gb = union([gb] + cut)\n"
    "                    gcx, gcy, gz = fit_camera(gb, fill=0.8, zmin=0.45, zmax=1.5)\n"
    "                if gz < max(0.6, 0.6 * z0):\n"
    "                    gb, (gcx, gcy, gz) = g0\n")
assert "# v6: pull in" not in src, "already patched"
assert src.count(OLD) == 1, "anchor not found"
src = src.replace(OLD, NEW)
path.write_bytes(src.replace("\n", NL).encode("utf-8"))
print("patched v6 engine", path)
