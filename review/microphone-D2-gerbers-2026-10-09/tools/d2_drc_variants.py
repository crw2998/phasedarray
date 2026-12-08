"""Scratch variants of the D2 board for DRC cross-checks.  Nothing in the repository is modified.

    d2_drc_variants.py SRC_PCB OUT_POLY_PCB

OUT_POLY_PCB = the D2 board with MK1 pad 5's stroked circle (which KiCad's DRC measures as a zero-width
circle) replaced by a filled ring polygon of the same radii, 0.60 to 1.04 mm.  No copper is moved.
"""
import sys, math
src, out = sys.argv[1:3]
t = open(src).read()
old = ("\t\t\t\t(gr_circle\n\t\t\t\t\t(center 0 0.81)\n\t\t\t\t\t(end 0.82 0.81)\n\t\t\t\t\t(width 0.44)\n\t\t\t\t\t(fill no)\n\t\t\t\t)\n")
assert t.count(old) == 1, "MK1 pad 5 ring primitive not found exactly once"
n = 96
outer = [(1.04 * math.cos(2 * math.pi * i / n), 0.81 + 1.04 * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]
inner = [(0.60 * math.cos(-2 * math.pi * i / n), 0.81 + 0.60 * math.sin(-2 * math.pi * i / n)) for i in range(n + 1)]
poly = ("\t\t\t\t(gr_poly\n\t\t\t\t\t(pts\n\t\t\t\t\t\t" + " ".join(f"(xy {x:.6f} {y:.6f})" for x, y in outer + inner)
        + "\n\t\t\t\t\t)\n\t\t\t\t\t(width 0)\n\t\t\t\t\t(fill yes)\n\t\t\t\t)\n")
open(out, "w").write(t.replace(old, poly))
print("polygon-ring variant written:", out)
