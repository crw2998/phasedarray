"""Small-gap checks on the D2 top copper, and the key gaps after JLC's usual line compensation.

    notches_and_compensation.py D2_DIR
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d2common as C
from shapely.ops import unary_union
from shapely.geometry import box
cg = C.cg
rel = sys.argv[1]
cu = C.layer(rel, "F_Cu")
img = cg.paint(cu)
MK1 = box(11.5, 34 - 26, 18, 34 - 20)
print("Narrow gaps between copper edges (notches a fabricator's CAM may fill with copper), F.Cu, D2")
for w in (0.05, 0.10, 0.127):
    closed = img.buffer(w / 2, join_style="mitre").buffer(-w / 2, join_style="mitre")
    ps = [p for p in C.polys(closed.difference(img.buffer(1e-5))) if p.area > 1e-5]
    near = [p for p in ps if p.intersects(MK1)]
    print(f"   gaps narrower than {w:.3f} mm: {len(ps)} places, {sum(p.area for p in ps):.5f} mm2 in total; {len(near)} of them near MK1 (largest {max([p.area for p in near] or [0]):.5f} mm2)")
nets = {}
for i, o in enumerate(cu):
    nets.setdefault(C.net_of(o) or f"(no net {i})", []).append(o.geom)
nets = {n: unary_union(v) for n, v in nets.items()}
w = 0.127
closed = img.buffer(w / 2, join_style="mitre").buffer(-w / 2, join_style="mitre")
bridges = []
for p in C.polys(closed.difference(img.buffer(1e-5))):
    if p.area < 1e-6:
        continue
    touching = sorted(n for n, g in nets.items() if g.distance(p) < 1e-4)
    if len(touching) > 1:
        bridges.append((round(p.area, 6), touching, C.top(p.centroid.x, p.centroid.y)))
print(f"   fills of gaps up to 0.127 mm that would join two different nets: {bridges or 'none'}")

print("\nKey gaps after JLC's line compensation (measured on the D1 production data as +7.5 um on every copper edge)")
trk = unary_union([o.geom for o in cu if C.net_of(o) == "Net-(J1-LR)" and o.kind == "draw"])
pad = {n: next(o.geom for o in cu if C.pad_of(o) == f"MK1.{n}") for n in "12345"}
g = 0.0075
rows = [("LR track to ground ring", trk, pad["5"]), ("LR pad 4 to ground ring", pad["4"], pad["5"]),
        ("LR pad 4 to CLK pad 3 (smallest gap on the board, as in D1)", pad["4"], pad["3"]),
        ("VDD pad 2 to DATA pad 1 (same)", pad["2"], pad["1"])]
for name, a, b in rows:
    print(f"   {name}: {a.distance(b):.4f} mm as drawn, {a.buffer(g).distance(b.buffer(g)):.4f} mm compensated")
zone = unary_union([o.geom for o in cu if C.net_of(o) == "GND" and o.kind == "region"])
print(f"   LR track to ground pour: {trk.distance(zone):.4f} mm as drawn (JLC does not compensate pour-to-track gaps below their own minimum)")
