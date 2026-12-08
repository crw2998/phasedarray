"""Minimum copper-to-copper spacing between every pair of different nets, from the Gerber images.

    net_clearances.py RELEASE_DIR OUT_JSON [LABEL]

Copper is grouped by the X2 net attribute carried by each pad, track and zone region.  Reports every
pair closer than 0.25 mm with the place where it happens, the spacing of the Net-(J1-LR) copper
to each neighbour, and copper spacing to the board edge and to the non-plated holes.
"""
import sys, os, json, itertools
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d2common as C
from shapely.ops import unary_union, nearest_points
from shapely.geometry import LineString
cg = C.cg

rel, out_json = sys.argv[1:3]
label = sys.argv[3] if len(sys.argv) > 3 else os.path.basename(rel)
RULE = 0.15
res = {"label": label, "rule_mm": RULE, "layers": {}}
print(f"{label}: design rule for net-to-net copper spacing is {RULE:.2f} mm")
for key in ("F_Cu", "B_Cu"):
    objs = C.layer(rel, key)
    groups, n_anon = {}, 0
    for o in objs:
        if not o.dark:
            raise SystemExit("clear-polarity object in a copper layer: grouping by net would be wrong")
        n = C.net_of(o)
        if n is None or n == "":
            n_anon += 1
            n = f"(no net) {C.pad_of(o) or 'object'} #{n_anon}"
        groups.setdefault(n, []).append(o.geom)
    nets = {n: unary_union(g) for n, g in groups.items()}
    rows = []
    for a, b in itertools.combinations(sorted(nets), 2):
        d = nets[a].distance(nets[b])
        pa, pb = nearest_points(nets[a], nets[b])
        ov = nets[a].intersection(nets[b]).area if d == 0 else 0.0
        rows.append({"a": a, "b": b, "gap_mm": round(d, 5), "overlap_mm2": round(ov, 6),
                     "at_top_view": C.top((pa.x + pb.x) / 2, (pa.y + pb.y) / 2)})
    rows.sort(key=lambda r: r["gap_mm"])
    print(f"\n=== {key}: {len(nets)} net groups, {len(rows)} pairs; smallest spacing {rows[0]['gap_mm']:.4f} mm")
    print(f"   pairs closer than 0.25 mm:")
    for r in rows:
        if r["gap_mm"] < 0.25:
            flag = "OVERLAP %.6f mm2" % r["overlap_mm2"] if r["gap_mm"] == 0 else ("BELOW RULE" if r["gap_mm"] < RULE - 1e-6 else "")
            print(f"     {r['gap_mm']:.4f}  {r['a']:<16} | {r['b']:<16} at {r['at_top_view']}  {flag}")
    lr = [r for r in rows if "Net-(J1-LR)" in (r["a"], r["b"])]
    if lr:
        print("   Net-(J1-LR) to each other net:")
        for r in lr:
            other = r["b"] if r["a"] == "Net-(J1-LR)" else r["a"]
            print(f"     {r['gap_mm']:.4f}  to {other:<18} at {r['at_top_view']}")
    allcu = unary_union(list(nets.values()))
    edge = C.UNIT.exterior.distance(allcu)
    res["layers"][key] = {"pairs_under_0.25": [r for r in rows if r["gap_mm"] < 0.25], "min_gap_mm": rows[0]["gap_mm"],
                          "below_rule": [r for r in rows if r["gap_mm"] < RULE - 1e-6], "lr_pairs": lr,
                          "copper_to_board_edge_mm": round(edge, 5)}
    print(f"   copper to board edge: {edge:.4f} mm")
    npth = C.drills(rel, "NPTH")
    hrows = []
    for h in npth:
        d = h.geom.distance(allcu)
        hrows.append({"hole_top_view": C.top(*h.pos), "tool": h.ap, "kind": h.kind, "copper_gap_mm": round(d, 5)})
    for h in hrows:
        print(f"   NPTH {h['kind']:<5} {h['tool']:<10} at {h['hole_top_view']}: copper {h['copper_gap_mm']:.4f} mm from the hole wall")
    res["layers"][key]["npth"] = hrows
json.dump(res, open(out_json, "w"), indent=1)
