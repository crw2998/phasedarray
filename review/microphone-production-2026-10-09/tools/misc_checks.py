"""Remaining checks: panel numbers, V-cut proximity, mask webs, silkscreen edits, BOM/CPL vs copper lands."""
import sys, os, math, json, csv, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg, layers as L
import shapely
from shapely.geometry import Point, box
from shapely.ops import unary_union, nearest_points
orig_dir, ok_dir, job, repo, out_json = sys.argv[1:6]
res = {}
def parts(g): return [g] if g.geom_type == "Polygon" else list(getattr(g, "geoms", []))

# ---- panel
print("== panel (ODB++ set step, panel frame mm, origin lower-left, Y up)")
prof = open(os.path.join(job, "steps", "set", "profile")).read()
xy = [(float(a) * 25.4, float(b) * 25.4) for a, b in re.findall(r"O[BS] ([\d\.]+) ([\d\.]+)", prof)]
W, H = max(x for x, y in xy), max(y for x, y in xy)
vc = cg.read_odb(job, "set", "vcut")
vlines = sorted({round(o.extra["pts"][0][0], 3) for o in vc if o.kind == "draw" and ".vcut" in o.attrs and abs(o.extra["pts"][0][0] - o.extra["pts"][1][0]) < 1e-6 and abs(o.extra["pts"][0][1] - o.extra["pts"][1][1]) > 60})
texts = [(o.extra["text"], round(o.pos[0], 2), round(o.pos[1], 2)) for o in vc if o.kind == "text"]
fid = sorted((round(o.pos[0], 3), round(o.pos[1], 3)) for o in cg.read_odb(job, "set", "tl"))
fid_b = sorted((round(o.pos[0], 3), round(o.pos[1], 3)) for o in cg.read_odb(job, "set", "bl"))
tool = sorted((round(o.pos[0], 3), round(o.pos[1], 3)) for o in cg.read_odb(job, "set", "drl"))
ko_edit = cg.read_odb(job, "edit", "ko")
edges = [{"from": [round(v, 3) for v in o.extra["pts"][0]], "to": [round(v, 3) for v in o.extra["pts"][1]], "vcut": ".vcut" in o.attrs} for o in ko_edit if o.kind == "draw" and max(abs(o.extra["pts"][0][0] - o.extra["pts"][1][0]), abs(o.extra["pts"][0][1] - o.extra["pts"][1][1])) > 20]
res["panel"] = {"size_mm": [round(W, 3), round(H, 3)], "vcut_line_positions_x_mm_incl_panel_edges": vlines, "vcut_drawing_texts": texts,
                "fiducials_top": fid, "fiducials_bottom_same": fid == fid_b, "tooling_holes": tool, "unit_edges_unit_frame": edges}
print(f"   size {W:.3f} x {H:.3f}; full-height '.vcut' lines at X = {vlines}")
print("   V-cut drawing texts:", [t[0] for t in texts])
print("   unit outline segments (unit frame, Y up) and their .vcut attribute:")
for e in edges: print(f"      {e['from']} -> {e['to']}   {'V-CUT' if e['vcut'] else 'routed'}")
print("   fiducials (Ø1.05 Cu both sides, same positions bottom:", fid == fid_b, "):", fid)
print("      min distance fiducial centre to panel edge:", round(min(min(x, W - x, y, H - y) for x, y in fid), 3), "mm; asymmetric:", len({y for x, y in fid}) > 2)
print("   tooling holes Ø2.05 NPTH:", tool)

# ---- features near the V-cut edges (unit top-view frame)
print("\n== unit features within 5 mm of a V-cut edge (x = 0 or x = 30)")
near = []
for o in L.release(orig_dir, "F_Cu"):
    if o.kind == "flash" and ".P" in o.attrs:
        b = o.geom.bounds; d = min(b[0], cg.BOARD_W - b[2])
        if d < 5: near.append((round(d, 3), f"{o.attrs['.P'][0]}.{o.attrs['.P'][1]} land", L.top(*o.pos)))
for name, x, y, r in (("H1 datum hole", 4, 25, 1.025), ("H3 clamp hole", 4, 30, 1.225), ("H4 clamp hole", 26, 30, 1.225), ("H2 datum slot", 26, 25, 1.5),
                      ("bearing region S1 (R2.5)", 4, 30, 2.5), ("bearing region S2 (R2.5)", 26, 30, 2.5), ("MK1 body edge", 14, 23, 2.0), ("acoustic port", 14.68, 23, 0.425)):
    d = min(x - r, cg.BOARD_W - (x + r)); near.append((round(d, 3), name, (x, y)))
near.sort()
for d, n, p in near: print(f"   {d:6.3f} mm  {n:28} at {p}")
res["vcut_proximity"] = [{"distance_mm": d, "feature": n, "top_view_xy": list(p)} for d, n, p in near]

# ---- mask webs
print("\n== narrowest solder-mask webs between separate openings (top side)")
for tag, g in (("release", cg.paint(L.release(orig_dir, "F_Mask"))), ("final", cg.paint(L.cam_gerber(ok_dir, "F_Mask")).intersection(L.UNIT.buffer(-0.2)))):
    ps = parts(g); webs = []
    for i in range(len(ps)):
        for j in range(i + 1, len(ps)):
            d = ps[i].distance(ps[j])
            if d < 0.3:
                a, b = nearest_points(ps[i], ps[j]); webs.append((round(d, 4), L.top((a.x + b.x) / 2, (a.y + b.y) / 2)))
    webs.sort()
    res.setdefault("mask_webs_top", {})[tag] = webs[:8]
    print(f"   {tag}: " + ", ".join(f"{d:.3f} @ {p}" for d, p in webs[:8]))

# ---- silk
print("\n== top silkscreen edits")
A, B = cg.paint(L.release(orig_dir, "F_Silk")), cg.paint(L.cam_gerber(ok_dir, "F_Silk"))
rem, addd = A.difference(B), B.difference(A)
print(f"   release {A.area:.3f} mm2, final {B.area:.3f} mm2, removed {rem.area:.3f} mm2 in {len(parts(rem))} pieces, added {addd.area:.4f} mm2")
maskfin = cg.paint(L.cam_gerber(ok_dir, "F_Mask"))
inside = rem.intersection(maskfin.buffer(0.16)).area
print(f"   removed silk lying within 0.16 mm of a final mask opening: {100 * inside / rem.area:.1f} %  (i.e. clipping around openings)")
marker = box(11.55, cg.BOARD_H - 21.45, 11.95, cg.BOARD_H - 21.05)
print(f"   MK1 pin-1 triangle (silk): release {A.intersection(marker).area:.4f} mm2 -> final {B.intersection(marker).area:.4f} mm2")
res["silk_top"] = {"release_area": round(A.area, 4), "final_area": round(B.area, 4), "removed_area": round(rem.area, 4), "added_area": round(addd.area, 5),
                   "removed_within_0.16mm_of_mask_opening_pct": round(100 * inside / rem.area, 1),
                   "mk1_pin1_marker_area": [round(A.intersection(marker).area, 4), round(B.intersection(marker).area, 4)]}
Bb = cg.paint(L.cam_gerber(ok_dir, "B_Silk"))
print(f"   bottom silkscreen final area: {Bb.area:.4f} mm2 (release has none)")
res["silk_bottom_final_area"] = round(Bb.area, 5)

# ---- BOM / CPL vs lands
print("\n== BOM and supplier-corrected CPL vs copper lands (baseline files; the order's own assembly files are not in this package)")
bom = list(csv.DictReader(open(os.path.join(repo, "jlcpcb/E4-D1/module/jlc-smt-bom.csv"), newline="")))
cpl = {r["Designator"]: r for r in csv.DictReader(open(os.path.join(repo, "review/jlc-placement/candidate/module/jlc-smt-cpl.csv"), newline=""))}
lands = {}
for o in L.release(orig_dir, "F_Cu"):
    if o.kind == "flash" and ".P" in o.attrs:
        lands.setdefault(o.attrs[".P"][0], {})[o.attrs[".P"][1]] = L.top(*o.pos)
rows = []
for b in bom:
    ref = b["Designator"]; c = cpl[ref]
    x, y, rot = float(c["Mid X"].replace("mm", "")), -float(c["Mid Y"].replace("mm", "")), float(c["Rotation"])
    p = lands[ref]
    if ref == "MK1":
        cx = sum(p[k][0] for k in "1234") / 4; cy = sum(p[k][1] for k in "1234") / 4
        chk = f"signal-land centroid ({cx:.3f}, {cy:.3f}); CAD body centre (14.000, 23.000); CPL datum offset from body centre ({x-14:+.6f}, {y-23:+.6f})"
        ok = None
    else:
        (x1, y1), (x2, y2) = p["1"], p["2"]
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        axis = "horizontal" if abs(x1 - x2) > abs(y1 - y2) else "vertical"
        want = "horizontal" if rot % 180 == 0 else "vertical"
        ok = abs(mx - x) < 1e-3 and abs(my - y) < 1e-3 and axis == want
        chk = f"land midpoint ({mx:.3f}, {my:.3f}), land axis {axis}; CPL axis {want}"
    rows.append({"ref": ref, "value": b["Comment"], "lcsc": b["LCSC Part #"], "mpn": b["Manufacturer Part Number"], "cpl_top_view": [x, y, rot], "check": chk, "consistent": ok})
    print(f"   {ref:4} {b['Comment']:9} {b['LCSC Part #']:9} {b['Manufacturer Part Number']:20} CPL ({x}, {y}, {rot:g} deg)  {chk}  -> {'OK' if ok else ('see MK1 note' if ok is None else 'MISMATCH')}")
print(f"   SMT placements in BOM: {len(bom)}; in CPL: {len(cpl)}; J1 in either: {'J1' in cpl or any(b['Designator'] == 'J1' for b in bom)}; all Top: {all(r['Layer'] == 'Top' for r in cpl.values())}")
res["bom_cpl_baseline"] = rows
json.dump(res, open(out_json, "w"), indent=1, default=str)
