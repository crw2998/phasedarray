"""Is the zone fill stored in the D2 board what KiCad's filler produces today?

    refill_compare.py RELEASE_DIR REFILLED_PLOT_DIR

REFILLED_PLOT_DIR holds F.Cu/B.Cu plotted from a scratch copy after `refill_scratch.py`.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d2common as C
cg = C.cg
rel, new = sys.argv[1:3]
print("Scratch copy of the D2 board refilled with pcbnew 9.0.2 ZONE_FILLER, plotted, compared with the D2 release Gerbers.")
for key in ("F_Cu", "B_Cu"):
    a, b = cg.paint(C.layer(rel, key)), cg.paint(C.layer(new, key))
    sd = a.symmetric_difference(b)
    t = 0.0
    for step in (0.0005, 0.001, 0.002, 0.003, 0.005, 0.0075, 0.01, 0.02, 0.05):
        if sd.buffer(-step).area > 1e-9:
            t = step
        else:
            break
    print(f"   {key}: release {a.area:.4f} mm2, refilled {b.area:.4f} mm2, symmetric difference {sd.area:.5f} mm2 in {len(C.polys(sd))} pieces, "
          f"none thicker than {2*t*1000:.0f} um")
