"""Bracket what KiCad's DRC measures at MK1 pad 5: add one short Net-(J1-LR) probe segment tangent to the ring
at a chosen centre-line radius (at 135 deg, upper-left of the acoustic axis) and read back the reported clearance."""
import sys, math, uuid
src, out, rc = sys.argv[1], sys.argv[2], float(sys.argv[3])
t = open(src).read()
cx, cy = 14.68, 23.0
a = math.radians(225)                     # board frame, Y down: up-left of the axis
px, py = cx + rc * math.cos(a), cy + rc * math.sin(a)
tx, ty = -math.sin(a), math.cos(a)        # tangent direction
h = 0.03
seg = (f'\t(segment\n\t\t(start {px - h*tx:.6f} {py - h*ty:.6f})\n\t\t(end {px + h*tx:.6f} {py + h*ty:.6f})\n\t\t(width 0.2)\n'
       f'\t\t(layer "F.Cu")\n\t\t(net 5)\n\t\t(uuid "{uuid.uuid4()}")\n\t)\n')
cut = t.rstrip().rfind("\t(embedded_fonts no)")
open(out, "w").write(t[:cut] + seg + t[cut:])
