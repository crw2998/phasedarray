"""Build scratch variants of the released board to test what KiCad's DRC can see at the MK1 ring pad.

A  = released board + an obviously shorting Net-(J1-LR) stub drawn radially THROUGH the ring copper
B  = released board with the three ring-hugging LR segments pushed out to a 1.34 mm centreline radius
     (0.20 mm clear of the ring) -- used only as a geometry control, not a proposed layout
C  = released board with pad 5's unfilled 360-degree gr_circle replaced by an equivalent filled ring polygon
"""
import sys, re, math, uuid
src, outA, outB, outC = sys.argv[1:5]
t = open(src).read()
assert t.rstrip().endswith(")")
def seg(x1, y1, x2, y2, w, net):
    return (f'\t(segment\n\t\t(start {x1} {y1})\n\t\t(end {x2} {y2})\n\t\t(width {w})\n\t\t(layer "F.Cu")\n'
            f'\t\t(net {net})\n\t\t(uuid "{uuid.uuid4()}")\n\t)\n')
cut = t.rstrip().rfind("\t(embedded_fonts no)")
# A: stub from the LR track straight into the middle of the ring band (ring spans x 15.28..15.72 at y=23)
A = t[:cut] + seg(15.79, 23.0, 15.45, 23.0, 0.2, 5) + t[cut:]
open(outA, "w").write(A)
# B: move the three hugging segments outward
B = t
rep = [("(start 15.79 23.459778)\n\t\t(end 15.139778 24.11)", "(start 16.02 23.555055)\n\t\t(end 15.235055 24.34)"),
       ("(start 15.79 12.086925)\n\t\t(end 15.79 23.459778)", "(start 15.79 12.086925)\n\t\t(end 15.79 21.4)"),
       ("(start 15.139778 24.11)\n\t\t(end 13.46 24.11)", "(start 15.235055 24.34)\n\t\t(end 13.46 24.34)")]
for a, b in rep:
    assert a in B, a
    B = B.replace(a, b)
cutB = B.rstrip().rfind("\t(embedded_fonts no)")
B = B[:cutB] + seg(15.79, 21.4, 16.02, 21.63, 0.2, 5) + seg(16.02, 21.63, 16.02, 23.555055, 0.2, 5) + B[cutB:]
open(outB, "w").write(B)
# C: replace the gr_circle primitive of pad 5 with a filled polygon ring (keyhole), same radii 0.60..1.04
old = ("\t\t\t\t(gr_circle\n\t\t\t\t\t(center 0 0.81)\n\t\t\t\t\t(end 0.82 0.81)\n\t\t\t\t\t(width 0.44)\n\t\t\t\t\t(fill no)\n\t\t\t\t)\n")
assert old in t
n = 96
outer = [(1.04 * math.cos(2 * math.pi * i / n), 0.81 + 1.04 * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]
inner = [(0.60 * math.cos(-2 * math.pi * i / n), 0.81 + 0.60 * math.sin(-2 * math.pi * i / n)) for i in range(n + 1)]
pts = outer + inner
poly = "\t\t\t\t(gr_poly\n\t\t\t\t\t(pts\n\t\t\t\t\t\t" + " ".join(f"(xy {x:.6f} {y:.6f})" for x, y in pts) + "\n\t\t\t\t\t)\n\t\t\t\t\t(width 0)\n\t\t\t\t\t(fill yes)\n\t\t\t\t)\n"
open(outC, "w").write(t.replace(old, poly))
print("variants written")
