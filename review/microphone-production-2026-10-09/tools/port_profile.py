"""Radial profile of every layer around the acoustic axis (14.68, 23.00): release vs JLC final.

For each layer, cast 720 rays from the axis and record the radial intervals where the layer is
present.  Reports min/max of each interval edge, i.e. the as-drawn inner/outer radii.
"""
import sys, os, math, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg, layers as L
from shapely.geometry import Point, LineString
from shapely import affinity
orig_dir, ok_dir, job, out_json = sys.argv[1:5]
CX, CY = 14.68, cg.BOARD_H - 23.0
RMAX = 1.6
N = 720

def profile(g):
    """-> list of interval lists per ray"""
    rows = []
    for k in range(N):
        a = 2 * math.pi * k / N
        ray = LineString([(CX, CY), (CX + RMAX * math.cos(a), CY + RMAX * math.sin(a))])
        inter = ray.intersection(g)
        segs = []
        if not inter.is_empty:
            parts = [inter] if inter.geom_type == "LineString" else [s for s in getattr(inter, "geoms", []) if s.geom_type == "LineString"]
            for s in parts:
                d0 = math.hypot(s.coords[0][0] - CX, s.coords[0][1] - CY); d1 = math.hypot(s.coords[-1][0] - CX, s.coords[-1][1] - CY)
                if abs(d1 - d0) > 1e-6: segs.append((min(d0, d1), max(d0, d1)))
        rows.append(sorted(segs))
    return rows

def summarize(rows):
    """describe: centre disc (interval starting at 0) and first ring interval"""
    disc = [r[0][1] for r in rows if r and r[0][0] < 1e-6]
    def first_ring(r):
        for a, b in r:
            if a > 1e-6: return (a, b)
        return None
    rings = [first_ring(r) for r in rows]
    have = [x for x in rings if x]
    out = {}
    if disc: out["centre_disc_outer_r"] = [round(min(disc), 4), round(max(disc), 4), f"{len(disc)}/{N} rays"]
    if have:
        out["ring_inner_r"] = [round(min(a for a, b in have), 4), round(max(a for a, b in have), 4)]
        out["ring_outer_r"] = [round(min(b for a, b in have), 4), round(max(b for a, b in have), 4)]
        out["ring_rays"] = f"{len(have)}/{N}"
    return out

res = {}
def layer_pair(key):
    rel = cg.paint(L.release(orig_dir, key))
    cam = L.cam_gerber(ok_dir, key)
    fin = cg.paint(cam) if cam is not None else cg.paint(L.odb(job, "edit", key))
    return rel, fin
for key in ("F_Cu", "F_Mask", "F_Paste", "B_Cu", "B_Mask"):
    rel, fin = layer_pair(key)
    res[key] = {"release": summarize(profile(rel)), "jlc_final": summarize(profile(fin))}
# drill
rel_np = [affinity.translate(o.geom, 0, cg.BOARD_H) for o in cg.read_excellon(os.path.join(orig_dir, "mic-module-D1-NPTH.drl"))]
from shapely.ops import unary_union
res["NPTH_drill"] = {"release": summarize(profile(unary_union(rel_np))),
                     "jlc_final": summarize(profile(unary_union([o.geom for o in cg.read_odb(job, "edit", "drl")])))}
res["via_plug_layer_sk"] = {"jlc_final": summarize(profile(unary_union([o.geom for o in cg.read_odb(job, "edit", "sk")]) ))}
for k, v in res.items():
    print(f"{k}")
    for src, d in v.items():
        print(f"    {src:10} {d}")
# sector structure of the paste ring
rel_p, fin_p = layer_pair("F_Paste")
for tag, g in (("release", rel_p), ("jlc_final(ODB gtp)", fin_p)):
    zone = Point(CX, CY).buffer(1.2)
    parts = [p for p in (g.geoms if hasattr(g, "geoms") else [g]) if p.intersects(zone) and Point(CX, CY).distance(p.centroid) < 1.1 and p.centroid.x > 13.6]
    print(f"paste objects within the ring zone, {tag}: {len(parts)}")
    for p in sorted(parts, key=lambda p: math.atan2(p.centroid.y - CY, p.centroid.x - CX)):
        rr = [math.hypot(x - CX, y - CY) for x, y in p.exterior.coords]
        ang = math.degrees(math.atan2(p.centroid.y - CY, p.centroid.x - CX))
        print(f"     sector centroid angle {ang:7.1f} deg  r {min(rr):.4f}..{max(rr):.4f}  area {p.area:.5f}")
    res.setdefault("paste_sectors", {})[tag] = len(parts)
json.dump(res, open(out_json, "w"), indent=1)
