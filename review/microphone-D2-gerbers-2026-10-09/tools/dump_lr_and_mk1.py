"""List every Net-(J1-LR) object and every MK1 pad in a release directory, with distances from the acoustic axis."""
import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d2common as C
from shapely.geometry import Point

d = sys.argv[1]
ax = Point(C.AXIS_U)
objs = C.layer(d, "F_Cu")
print("Net-(J1-LR) objects on F.Cu (top-view coordinates, mm):")
for o in objs:
    if C.net_of(o) != "Net-(J1-LR)":
        continue
    if o.kind == "draw":
        (x1, y1), (x2, y2) = o.extra["pts"]
        a, b = C.top(x1, y1), C.top(x2, y2)
        from shapely.geometry import LineString
        cl = LineString([(x1, y1), (x2, y2)])
        print(f"  track w={o.extra['width']:.3f}  {a} -> {b}  len {cl.length:.4f}  centre-line to axis {cl.distance(ax):.4f}  copper edge to axis {o.geom.distance(ax):.4f}")
    else:
        print(f"  {o.kind} pad {C.pad_of(o)} at {C.top(*o.pos)} ap {o.ap}  bounds(top) x {o.geom.bounds[0]:.4f}..{o.geom.bounds[2]:.4f}  y {34-o.geom.bounds[3]:.4f}..{34-o.geom.bounds[1]:.4f}")
print("\nMK1 pads on F.Cu:")
for o in objs:
    p = o.attrs.get(".P")
    if p and p[0] == "MK1":
        b = o.geom.bounds
        r_in = o.geom.distance(ax)
        r_out = max(math.hypot(x - C.AXIS_U[0], y - C.AXIS_U[1]) for x, y in (o.geom.exterior.coords if o.geom.geom_type == 'Polygon' else o.geom.convex_hull.exterior.coords))
        print(f"  MK1.{p[1]:<2} net {C.net_of(o):<16} at {C.top(*o.pos)}  x {b[0]:.4f}..{b[2]:.4f}  y {34-b[3]:.4f}..{34-b[1]:.4f}  area {o.geom.area:.5f}  radial extent from axis {r_in:.4f}..{r_out:.4f}  pinfn {p[2] if len(p)>2 else ''}")
