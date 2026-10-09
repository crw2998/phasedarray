"""Classify every copper change made by JLC CAM, and measure widths/clearances, release vs final."""
import sys, os, math, json, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg, layers as L
import shapely
from shapely.geometry import Point, box
from shapely.ops import unary_union
orig_dir, ok_dir, job, out_json = sys.argv[1:5]
res = {}

def parts(g): return [g] if g.geom_type == "Polygon" else list(getattr(g, "geoms", []))
def thick(p):
    try: return 2 * shapely.maximum_inscribed_circle(p).length
    except Exception: return 0.0

NPTH = {"acoustic": (14.68, 23.0, 0.625), "H1": (4.0, 25.0, 1.225), "H3": (4.0, 30.0, 1.425), "H4": (26.0, 30.0, 1.425),
        "J1 peg L": (6.21, 5.96, 1.85), "J1 peg R": (18.91, 5.96, 1.85)}
for key in ("F_Cu", "B_Cu"):
    A = cg.paint(L.release(orig_dir, key))
    B = cg.paint(L.cam_gerber(ok_dir, key)).intersection(L.UNIT.buffer(0.3))
    # model of the EXPECTED CAM processing: +7.5 um etch compensation, then V-cut pull-back and NPTH relief
    model = A.buffer(0.0075, quad_segs=16)
    model = model.difference(box(-1, -1, 0.4, 35)).difference(box(29.6, -1, 31, 35))
    for n, (x, y, r) in NPTH.items():
        model = model.difference(Point(x, cg.BOARD_H - y).buffer(r, quad_segs=64))
    extra = B.difference(model.buffer(0.004))      # copper present in final but not explained by the model
    missing = model.difference(B.buffer(0.004))    # copper expected by the model but absent in final
    r = {"release_area": round(A.area, 4), "final_area": round(B.area, 4),
         "unexplained_added": [], "unexplained_removed": []}
    for tag, g in (("unexplained_added", extra), ("unexplained_removed", missing)):
        for p in parts(g):
            if p.area < 2e-5: continue
            c = p.representative_point()
            r[tag].append({"top_view_at": [round(c.x, 3), round(cg.BOARD_H - c.y, 3)], "area_um2": round(p.area * 1e6), "thickness_um": round(thick(p) * 1000, 1)})
    res[key] = r
    print(f"\n=== {key}: release {A.area:.3f} mm2 -> final {B.area:.3f} mm2")
    print("   expected-CAM model = release grown 7.5 um/edge, minus 0.40 mm V-cut pull-back on left/right edges, minus NPTH relief (drill radius + 0.20 mm)")
    for tag in ("unexplained_added", "unexplained_removed"):
        print(f"   {tag}: {len(r[tag])}")
        for b in sorted(r[tag], key=lambda b: -b["area_um2"]):
            print(f"       at {b['top_view_at']}  area {b['area_um2']} um2  thickness {b['thickness_um']} um")

# neck fills from the ODB edit step
print("\n=== JLC 'neck fill' copper (attribute .silver_neckfill) in the top copper")
ed = L.odb(job, "edit", "F_Cu")
nf = [o for o in ed if ".silver_neckfill" in o.attrs]
u = unary_union([o.geom for o in nf])
rel_objs = L.release(orig_dir, "F_Cu")
res["neck_fills"] = []
for p in parts(u):
    c = p.representative_point()
    touching = sorted({(o.attrs.get(".N", ("",))[0]) for o in rel_objs if o.geom.buffer(0.01).intersects(p) and o.attrs.get(".N")})
    res["neck_fills"].append({"top_view_at": [round(c.x, 3), round(cg.BOARD_H - c.y, 3)], "area_um2": round(p.area * 1e6), "touches_release_nets": touching})
    print(f"   at {L.top(c.x, c.y)}  area {p.area*1e6:.0f} um2  touches release copper of nets: {touching}")

# conductor widths
print("\n=== drawn conductor widths (track apertures), release -> final")
wr = collections.Counter(round(o.extra["width"], 4) for o in L.release(orig_dir, "F_Cu") + L.release(orig_dir, "B_Cu") if o.kind == "draw")
wf = collections.Counter(round(o.extra["width"], 4) for o in L.odb(job, "edit", "F_Cu") + L.odb(job, "edit", "B_Cu") if o.kind == "draw" and o.dark)
print("   release:", dict(sorted(wr.items()))); print("   final:  ", dict(sorted(wf.items())))
res["track_widths"] = {"release": {str(k): v for k, v in wr.items()}, "final": {str(k): v for k, v in wf.items()}}

# island-to-island spacing
print("\n=== minimum copper-to-copper gap between separate copper islands on a layer")
for key in ("F_Cu", "B_Cu"):
    out = {}
    for tag, g in (("release", cg.paint(L.release(orig_dir, key))), ("final", cg.paint(L.cam_gerber(ok_dir, key)).intersection(L.UNIT.buffer(0.3)))):
        isl = parts(g)
        best = (9.0, None)
        for i in range(len(isl)):
            for j in range(i + 1, len(isl)):
                d = isl[i].distance(isl[j])
                if d < best[0]:
                    a, b = shapely.ops.nearest_points(isl[i], isl[j])
                    best = (d, L.top((a.x + b.x) / 2, (a.y + b.y) / 2))
        out[tag] = {"islands": len(isl), "min_gap_mm": round(best[0], 4), "top_view_at": best[1]}
    res.setdefault("min_island_gap", {})[key] = out
    print(f"   {key}: release {out['release']}  |  final {out['final']}")

# LR/GND junction size in the final copper
print("\n=== Net-(J1-LR) to GND-ring junctions, release vs final")
def junctions(objs_ring, objs_lr, fills=None):
    ring = unary_union(objs_ring); lr = unary_union(objs_lr)
    ov = ring.intersection(lr)
    return [(L.top(p.centroid.x, p.centroid.y), p.area * 1e6) for p in parts(ov) if p.area > 0]
rel_ring = [o.geom for o in rel_objs if o.attrs.get(".P") == ("MK1", "5")]
rel_lr = [o.geom for o in rel_objs if o.attrs.get(".N") == ("Net-(J1-LR)",)]
print("   release: ", [(a, f"{b:.0f} um2") for a, b in junctions(rel_ring, rel_lr)])
# in the final, identify the same objects by position: ring flash at (14.68, 22.19 top view) and the three hugging draws
fin_ring = [o.geom for o in ed if o.kind == "flash" and o.dark and o.pos and abs(o.pos[0] - 14.68) < 1e-3 and abs((cg.BOARD_H - o.pos[1]) - 22.19) < 1e-3]
fin_lr = [o.geom for o in ed if o.kind == "draw" and o.dark and any(Point(p).distance(Point(15.79, cg.BOARD_H - 23.4598)) < 2e-3 or Point(p).distance(Point(15.1398, cg.BOARD_H - 24.11)) < 2e-3 for p in o.extra["pts"])]
print(f"   final objects found: ring {len(fin_ring)}, LR draws {len(fin_lr)}")
print("   final (ring pad x LR tracks only): ", [(a, f"{b:.0f} um2") for a, b in junctions(fin_ring, fin_lr)])
bridge = unary_union(fin_ring).buffer(0).union(u)
print("   final incl. JLC neck fills bonded to the ring: ", [(a, f"{b:.0f} um2") for a, b in junctions([bridge], fin_lr)])
res["lr_gnd_junctions"] = {"release": junctions(rel_ring, rel_lr), "final": junctions(fin_ring, fin_lr), "final_with_neck_fills": junctions([bridge], fin_lr)}
json.dump(res, open(out_json, "w"), indent=1, default=str)
