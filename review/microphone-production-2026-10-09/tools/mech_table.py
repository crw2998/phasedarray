"""Mechanical / drill audit: every hole and slot, release vs JLC final (position, size, plating, copper + mask relief)."""
import sys, os, math, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg, layers as L
from shapely.geometry import Point, LineString, box
from shapely import affinity
from shapely.ops import unary_union
orig_dir, ok_dir, job, out_json = sys.argv[1:5]

rel_holes = []
for fn in ("mic-module-D1-PTH.drl", "mic-module-D1-NPTH.drl"):
    for o in cg.read_excellon(os.path.join(orig_dir, fn)):
        x, y = o.pos; rel_holes.append({"kind": o.kind, "plated": o.attrs["plated"], "d": o.extra["d"], "x": x, "y": cg.BOARD_H + y,
                                         "len": (o.extra["d"] + math.dist(*o.extra["pts"])) if o.kind == "slot" else None})
tools = {i: t for i, t in enumerate(cg.read_odb_tools(job, "edit", "drl"))}
cam_holes = []
for o in cg.read_odb(job, "edit", "drl"):
    kind = {"0": "plated", "1": "non_plated", "2": "via"}[o.attrs[".drill"]]
    m = [t for t in tools.values() if abs(t["DRILL_SIZE_MM"] - (o.geom.bounds[2] - o.geom.bounds[0])) < 2e-3][0]
    cam_holes.append({"x": o.pos[0], "y": o.pos[1], "drill": m["DRILL_SIZE_MM"], "finish": m["FINISH_SIZE_MM"], "type": m["TYPE"], "attr": kind})
# routed features in the CAM rout layer (ko) of the unit step
ko = cg.read_odb(job, "edit", "ko")
slot_objs = [o for o in ko if o.kind in ("draw", "arc") and 24.0 < (o.geom.bounds[0] + o.geom.bounds[2]) / 2 < 28.0 and 8.0 < (o.geom.bounds[1] + o.geom.bounds[3]) / 2 < 10.0]
sx0 = min(min(p[0] for p in o.extra["pts"]) for o in slot_objs); sx1 = max(max(p[0] for p in o.extra["pts"]) for o in slot_objs)
arcs = [o for o in slot_objs if o.kind == "arc"]
rad = math.dist(arcs[0].extra["pts"][0], arcs[0].extra["centre"])
cy = arcs[0].extra["centre"][1]
slot_cam = {"x": (sx0 + sx1) / 2, "y": cy, "length": (sx1 - sx0) + 2 * rad, "width": 2 * rad}

layers = {}
for key in ("F_Cu", "B_Cu", "F_Mask", "B_Mask"):
    layers[key] = (cg.paint(L.release(orig_dir, key)), cg.paint(L.cam_gerber(ok_dir, key)).intersection(L.UNIT.buffer(0.3)))

def relief(g, x, y, want_present):
    """radius from (x,y) to the first place the layer is present (copper) / absent (mask opening edge)"""
    out = []
    for k in range(180):
        a = 2 * math.pi * k / 180
        ray = LineString([(x, y), (x + 4 * math.cos(a), y + 4 * math.sin(a))])
        inter = ray.intersection(g)
        if want_present:   # distance to first copper
            out.append(4.0 if inter.is_empty else inter.distance(Point(x, y)))
        else:              # extent of opening containing the centre
            if inter.is_empty: out.append(0.0); continue
            parts = [inter] if inter.geom_type == "LineString" else [s for s in inter.geoms if s.geom_type == "LineString"]
            parts = [s for s in parts if s.distance(Point(x, y)) < 1e-6]
            out.append(max((Point(x, y).distance(Point(s.coords[-1])), Point(x, y).distance(Point(s.coords[0]))) [0] if True else 0 for s in parts) if parts else 0.0)
    return round(min(out), 4), round(max(out), 4)

rows = []
for h in rel_holes:
    x, y = h["x"], h["y"]
    if h["kind"] == "slot":
        c = slot_cam
        final = f"routed slot {c['length']:.3f} x {c['width']:.3f} in rout layer 'ko' (NON_PLATED rout tools), centre shift {math.hypot(c['x']-x, c['y']-y)*1000:.1f} um"
        ok = abs(c["length"] - h["len"]) < 0.01 and abs(c["width"] - h["d"]) < 0.01
        rec = {"feature": "slot", "release": f"NPTH slot {h['len']:.2f} x {h['d']:.2f}", "final": final}
    else:
        c = min(cam_holes, key=lambda q: math.hypot(q["x"] - x, q["y"] - y))
        shift = math.hypot(c["x"] - x, c["y"] - y) * 1000
        rec = {"feature": "hole", "release": f"{'PTH ' if h['plated'] else 'NPTH'} d{h['d']:.3f}",
               "final": f"{c['type']:10} finish {c['finish']:.3f} drill {c['drill']:.3f} shift {shift:.1f} um"}
        ok = abs(c["finish"] - h["d"]) < 1e-3 and shift < 1.0 and ((c["type"] == "NON_PLATED") == (not h["plated"]))
    rec.update({"top_view_xy": [round(x, 3), round(cg.BOARD_H - y, 3)], "consistent": ok})
    for key in ("F_Cu", "B_Cu"):
        rec[key + "_first_copper_r"] = {"release": relief(layers[key][0], x, y, True), "final": relief(layers[key][1], x, y, True)}
    for key in ("F_Mask", "B_Mask"):
        rec[key + "_opening_r"] = {"release": relief(layers[key][0], x, y, False), "final": relief(layers[key][1], x, y, False)}
    rows.append(rec)
print(f"{'top-view xy':16} {'release':22} {'JLC final':62} ok   Cu-free r top rel>fin / bot rel>fin      mask-open r top rel>fin / bot rel>fin")
for r in rows:
    c = lambda k: f"{r[k]['release'][0]:.3f}>{r[k]['final'][0]:.3f}"
    print(f"{str(tuple(r['top_view_xy'])):16} {r['release']:22} {r['final']:62} {str(r['consistent']):5} {c('F_Cu_first_copper_r'):13} / {c('B_Cu_first_copper_r'):13}        {c('F_Mask_opening_r'):13} / {c('B_Mask_opening_r'):13}")
print(f"\nholes: release {len(rel_holes)} (incl. 1 slot)  |  JLC drill layer {len(cam_holes)} + 1 routed slot")
print("JLC drill-layer hits by type:", {t: sum(1 for c in cam_holes if c['type'] == t) for t in sorted({c['type'] for c in cam_holes})})

# bottom support regions
S = {"S1 annulus R1.5-2.5 @H3": Point(4.0, cg.BOARD_H - 30.0).buffer(2.5).difference(Point(4.0, cg.BOARD_H - 30.0).buffer(1.5)),
     "S2 annulus R1.5-2.5 @H4": Point(26.0, cg.BOARD_H - 30.0).buffer(2.5).difference(Point(26.0, cg.BOARD_H - 30.0).buffer(1.5)),
     "S3 disc d3.0 @(15,17)": Point(15.0, cg.BOARD_H - 17.0).buffer(1.5)}
print("\nbottom bearing regions (release -> final):")
sup = {}
for name, reg in S.items():
    d = {}
    for key in ("B_Cu", "B_Mask", "F_Cu", "F_Mask"):
        a, b = layers[key]
        d[key] = {"release_cover_pct": round(100 * a.intersection(reg).area / reg.area, 2), "final_cover_pct": round(100 * b.intersection(reg).area / reg.area, 2),
                  "changed_area_mm2": round(a.symmetric_difference(b).intersection(reg).area, 5)}
    sup[name] = d
    print(f"   {name:26} B_Cu cover {d['B_Cu']['release_cover_pct']}% -> {d['B_Cu']['final_cover_pct']}% | B_Mask opening {d['B_Mask']['release_cover_pct']}% -> {d['B_Mask']['final_cover_pct']}% | changed area B_Cu {d['B_Cu']['changed_area_mm2']} mm2, B_Mask {d['B_Mask']['changed_area_mm2']} mm2")
json.dump({"holes": rows, "slot_cam": slot_cam, "support_regions": sup}, open(out_json, "w"), indent=1)
