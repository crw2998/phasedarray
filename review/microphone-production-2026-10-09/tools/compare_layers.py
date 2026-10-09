"""Layer-by-layer comparison: release Gerbers vs JLC import vs JLC final CAM data."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg, layers as L
import shapely
from shapely.geometry import box

orig_dir, ok_dir, job, out_json = sys.argv[1:5]

def max_dev(a, b):
    for t in (0.0005, 0.001, 0.002, 0.005, 0.0075, 0.01, 0.015, 0.02, 0.03, 0.05, 0.1, 0.2, 0.5, 1.0):
        if a.difference(b.buffer(t)).area < 1e-8 and b.difference(a.buffer(t)).area < 1e-8:
            return t
    return None

def blobs(g, min_thick=0.0):
    out = []
    polys = [g] if g.geom_type == "Polygon" else list(getattr(g, "geoms", []))
    for p in polys:
        if p.is_empty or p.area < 1e-9: continue
        try:
            thick = 2 * shapely.maximum_inscribed_circle(p).length
        except Exception:
            thick = float("nan")
        if thick >= min_thick:
            x0, y0, x1, y1 = p.bounds
            c = p.representative_point()
            out.append({"area_mm2": round(p.area, 5), "thickness_mm": round(thick, 4),
                        "top_view_bbox": [round(x0, 3), round(cg.BOARD_H - y1, 3), round(x1, 3), round(cg.BOARD_H - y0, 3)],
                        "top_view_at": [round(c.x, 3), round(cg.BOARD_H - c.y, 3)]})
    return sorted(out, key=lambda b: -b["thickness_mm"])

res = {}
for key in L.LAYERS:
    A = cg.paint(L.release(orig_dir, key))
    O = cg.paint(L.odb(job, "orig", key))
    N = cg.paint(L.odb(job, "net", key))
    E = cg.paint(L.odb(job, "edit", key))
    cam = L.cam_gerber(ok_dir, key)
    r = {"area_release": round(A.area, 4), "area_jlc_orig_step": round(O.area, 4), "area_jlc_edit_step": round(E.area, 4)}
    r["import_fidelity_release_vs_jlc_orig_mm"] = max_dev(A, O)
    r["jlc_net_vs_orig_mm"] = max_dev(N, O)
    if cam is not None:
        Bfull = cg.paint(cam)
        B = Bfull.intersection(L.UNIT.buffer(0.2))
        r["area_cam_gerber_unit"] = round(B.area, 4)
        r["cam_gerber_vs_jlc_edit_step_mm"] = max_dev(B, E.intersection(L.UNIT.buffer(0.2)))
        final = B
    else:
        r["area_cam_gerber_unit"] = None
        final = E
    r["final_source"] = "ok/ Gerber" if cam is not None else "ODB++ edit step (no Gerber for this layer in ok/)"
    removed, added = A.difference(final), final.difference(A)
    r["removed_area"] = round(removed.area, 4); r["added_area"] = round(added.area, 4)
    r["release_vs_final_max_dev_mm"] = max_dev(A, final)
    r["removed_blobs_over_40um"] = blobs(removed, 0.04)
    r["added_blobs_over_40um"] = blobs(added, 0.04)
    res[key] = r
    print(f"\n=== {key}: release {r['area_release']} mm2 | JLC orig {r['area_jlc_orig_step']} | JLC edit {r['area_jlc_edit_step']} | CAM gerber(unit) {r['area_cam_gerber_unit']}")
    print(f"    import fidelity (release vs JLC orig step): within {r['import_fidelity_release_vs_jlc_orig_mm']} mm; net vs orig: {r['jlc_net_vs_orig_mm']} mm")
    if cam is not None: print(f"    supplier consistency (ok/ Gerber vs ODB edit step): within {r['cam_gerber_vs_jlc_edit_step_mm']} mm")
    print(f"    release vs FINAL: removed {r['removed_area']} mm2, added {r['added_area']} mm2, max deviation {r['release_vs_final_max_dev_mm']} mm")
    for tag in ("removed_blobs_over_40um", "added_blobs_over_40um"):
        bl = r[tag]
        print(f"    {tag}: {len(bl)}")
        for b in bl[:40]:
            print(f"       thick {b['thickness_mm']:.3f}  area {b['area_mm2']:.4f}  at(top view) {b['top_view_at']}  bbox {b['top_view_bbox']}")
json.dump(res, open(out_json, "w"), indent=1)
