"""Is Net-(J1-LR) copper joined to the GND ring (MK1 pad 5) in the RELEASED top copper?"""
import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg, layers as L
from shapely.ops import unary_union
from shapely.geometry import Point
orig_dir, ok_dir, job = sys.argv[1:4]
rel = L.release(orig_dir, "F_Cu")
ring = [o for o in rel if o.attrs.get('.P') == ('MK1', '5')][0]
lr = [o for o in rel if o.attrs.get('.N') == ('Net-(J1-LR)',)]
gnd = [o for o in rel if o.attrs.get('.N') == ('GND',)]
print("objects on Net-(J1-LR):", [(o.kind, o.ap, o.attrs.get('.P')) for o in lr])
for o in lr:
    inter = o.geom.intersection(ring.geom)
    if inter.area > 0:
        b = inter.bounds
        print(f"  OVERLAP with GND ring pad: {o.kind} {o.ap} pts_top={[L.top(*p) for p in o.extra.get('pts', [])]} overlap area {inter.area*1e6:.0f} um^2, extent {max(b[2]-b[0], b[3]-b[1])*1000:.0f} um long")
lr_u = unary_union([o.geom for o in lr]); gnd_u = unary_union([o.geom for o in gnd])
ov = lr_u.intersection(gnd_u)
print(f"total overlap of all J1-LR copper with all GND copper (incl. pour): {ov.area*1e6:.0f} um^2 in {len(getattr(ov,'geoms',[ov]))} patch(es)")
for p in getattr(ov, 'geoms', [ov]):
    c = p.centroid; print(f"   patch at top-view ({c.x:.3f}, {cg.BOARD_H-c.y:.3f}) area {p.area*1e6:.0f} um^2")
# how deep does the J1-LR copper reach into the ring (radial)?
AX = Point(14.68, cg.BOARD_H - 23.0)
print(f"closest approach of J1-LR copper to the acoustic axis: r = {lr_u.distance(AX):.4f} mm; ring pad copper spans r = 0.600 .. 1.040 (polygonised 1.035-1.040)")
print(f"=> penetration into the ring at the tangent points: {1.04 - lr_u.distance(AX):.4f} mm (nominal), {1.035 - lr_u.distance(AX):.4f} mm (worst-case polygon)")
# does the GND pour itself touch the LR track anywhere else?
pour = [o for o in gnd if o.kind == 'region']
print("min distance J1-LR copper to GND *pour/regions* only:", round(min(o.geom.distance(lr_u) for o in pour), 4), "mm")
others = [o for o in gnd if o.kind != 'region' and o is not ring]
print("min distance J1-LR copper to other GND pads/tracks (excluding ring):", round(min(o.geom.distance(lr_u) for o in others), 4), "mm")
