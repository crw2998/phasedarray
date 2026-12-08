"""Copper narrower than the fabricator's minimum conductor width, from the Gerber images.

    narrow_copper.py D1_DIR D2_DIR

A morphological opening removes everything narrower than W.  Compares D2 with D1 so that anything
new in the refilled front pour stands out.  JLC's stated minimum conductor width for 1 oz two-layer
boards is 0.10 mm (0.127 mm recommended); the project's own rule is 0.15 mm.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d2common as C
cg = C.cg
d1, d2 = sys.argv[1:3]
for key in ("F_Cu", "B_Cu"):
    g = {t: cg.paint(C.layer(d, key)) for t, d in (("D1", d1), ("D2", d2))}
    print(f"\n{key}")
    for w in (0.10, 0.127, 0.15, 0.20):
        row = []
        for t in ("D1", "D2"):
            opened = g[t].buffer(-w / 2 + 1e-6, join_style="mitre").buffer(w / 2 - 1e-6, join_style="mitre")
            lost = g[t].difference(opened.buffer(1e-4))
            pieces = [p for p in C.polys(lost) if p.area > 2e-4]
            row.append((t, lost.area, pieces))
        print(f"   narrower than {w:.3f} mm: " + "; ".join(f"{t} {a:.4f} mm2 in {len(ps)} pieces over 0.0002 mm2" for t, a, ps in row))
        if w <= 0.15:
            for t, a, ps in row:
                for p in sorted(ps, key=lambda p: -p.area)[:6]:
                    c = p.representative_point()
                    print(f"        {t}: {p.area:.4f} mm2 at {C.top(c.x, c.y)}")
