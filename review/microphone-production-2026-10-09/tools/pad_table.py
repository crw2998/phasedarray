"""Per-pad table: copper land, solder-mask opening and paste aperture, release vs JLC final (top side + bottom PTH)."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg, layers as L
from shapely.geometry import Point
orig_dir, ok_dir, job, out_json = sys.argv[1:5]

def parts(g):
    return [g] if g.geom_type == "Polygon" else list(getattr(g, "geoms", []))

def blob_at(g, pt):
    for p in parts(g):
        if p.contains(pt) or p.distance(pt) < 1e-6:
            return p
    return None

def dims(p):
    if p is None: return None
    x0, y0, x1, y1 = p.bounds
    return [round(x1 - x0, 4), round(y1 - y0, 4), round(p.area, 5)]

rows = []
for side, cu, mask, paste in (("top", "F_Cu", "F_Mask", "F_Paste"), ("bottom", "B_Cu", "B_Mask", "B_Paste")):
    rel_cu_objs = L.release(orig_dir, cu)
    fin_cu_objs = L.cam_gerber(ok_dir, cu)
    rel_mask, fin_mask = cg.paint(L.release(orig_dir, mask)), cg.paint(L.cam_gerber(ok_dir, mask))
    rel_paste, fin_paste = cg.paint(L.release(orig_dir, paste)), cg.paint(L.odb(job, "edit", paste))
    # a land may be one flash, or (the ring) several small regions: collect flashes/regions lying mostly inside the released land
    fin_flashes = [o for o in fin_cu_objs if o.dark and o.geom is not None and o.kind in ("flash", "region") and o.geom.area < 50]
    for o in rel_cu_objs:
        if o.kind != "flash": continue
        ref = o.attrs.get(".P", o.attrs.get(".C", ("-",)))
        name = ".".join(ref) if ref != ("-",) else ("via" if o.ap == "C,0.6" else "feature")
        net = o.attrs.get(".N", ("",))[0]
        pt = Point(o.pos)
        # matching final copper flash = nearest dark flash
        grown = o.geom.buffer(0.03)
        members = [q.geom for q in fin_flashes if q.geom.intersects(o.geom) and q.geom.intersection(grown).area / q.geom.area > 0.9]
        from shapely.ops import unary_union
        class F: pass
        f = F(); f.geom = unary_union(members)
        moved = f.geom.centroid.distance(o.geom.centroid)
        probe = o.geom.representative_point() if not o.geom.contains(pt) else pt
        r = {"side": side, "pad": name, "net": net, "top_view_xy": list(L.top(*o.pos)),
             "cu_release": dims(o.geom), "cu_final": dims(f.geom), "cu_centre_shift_um": round(moved * 1000, 2),
             "mask_release": dims(blob_at(rel_mask, probe)), "mask_final": dims(blob_at(fin_mask, probe)),
             "paste_release": dims(blob_at(rel_paste, probe)), "paste_final": dims(blob_at(fin_paste, probe))}
        rows.append(r)

def f(d):
    return "      -       " if d is None else f"{d[0]:.3f}x{d[1]:.3f}"
print(f"{'side':6} {'pad':9} {'net':15} {'top-view xy':18} {'Cu release':12} {'Cu final':12} {'shift um':8} {'mask release':13} {'mask final':13} {'paste rel':12} {'paste final':12}")
for r in rows:
    flag = ""
    if r["mask_release"] and r["mask_final"]:
        dx = r["mask_final"][0] - r["mask_release"][0]; dy = r["mask_final"][1] - r["mask_release"][1]
        if max(abs(dx), abs(dy)) > 0.05: flag = f"  <-- mask opening changed by {dx:+.3f} x {dy:+.3f}"
    elif bool(r["mask_release"]) != bool(r["mask_final"]):
        flag = "  <-- mask opening presence changed"
    print(f"{r['side']:6} {r['pad']:9} {r['net'][:15]:15} {str(tuple(r['top_view_xy'])):18} {f(r['cu_release']):12} {f(r['cu_final']):12} {r['cu_centre_shift_um']:8.2f} {f(r['mask_release']):13} {f(r['mask_final']):13} {f(r['paste_release']):12} {f(r['paste_final']):12}{flag}")
json.dump(rows, open(out_json, "w"), indent=1)
