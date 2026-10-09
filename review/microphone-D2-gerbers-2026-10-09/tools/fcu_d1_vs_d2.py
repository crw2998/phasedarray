"""Where does the D2 top copper differ from D1, and by how much?

    fcu_d1_vs_d2.py D1_DIR D2_DIR OUT_JSON

D2's front zone was refilled, so the pour outline is re-polygonised over the whole board.  This
separates (a) the intended change, i.e. everything within 0.75 mm of an old or new LR track near MK1,
from (b) differences elsewhere, and bounds how far any copper edge moved in (b).
"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d2common as C
from shapely.ops import unary_union
from shapely.geometry import box
cg = C.cg

d1, d2, out_json = sys.argv[1:4]
o1, o2 = C.layer(d1, "F_Cu"), C.layer(d2, "F_Cu")
g1, g2 = cg.paint(o1), cg.paint(o2)
print(f"F.Cu copper area: D1 {g1.area:.4f} mm2, D2 {g2.area:.4f} mm2, difference {g2.area - g1.area:+.4f} mm2")


def moved_tracks(objs_a, objs_b):
    """LR tracks present in a but not in b (by end points)."""
    key = lambda o: tuple(sorted((round(p[0], 4), round(p[1], 4)) for p in o.extra["pts"]))
    kb = {key(o) for o in objs_b if o.kind == "draw" and C.net_of(o) == "Net-(J1-LR)"}
    return [o for o in objs_a if o.kind == "draw" and C.net_of(o) == "Net-(J1-LR)" and key(o) not in kb]


old_only, new_only = moved_tracks(o1, o2), moved_tracks(o2, o1)
print(f"LR track segments only in D1: {len(old_only)}, only in D2: {len(new_only)}")
for tag, lst in (("D1 only", old_only), ("D2 only", new_only)):
    for o in lst:
        a, b = o.extra["pts"]
        print(f"   {tag}: {C.top(*a)} -> {C.top(*b)}  w {o.extra['width']:.3f}")
# the reroute zone: old/new tracks that differ, restricted to the stretch that actually moved (top-view y >= 21.2)
changed = unary_union([o.geom for o in old_only + new_only]).intersection(box(0, 0, 30, 34 - 21.2))
zone = changed.buffer(0.75)
zb = zone.bounds
print(f"reroute neighbourhood = within 0.75 mm of a moved LR segment below y=21.2: top-view x {zb[0]:.2f}..{zb[2]:.2f}, y {34-zb[3]:.2f}..{34-zb[1]:.2f}")

removed, added = g1.difference(g2), g2.difference(g1)
print(f"copper removed (in D1, not in D2): {removed.area:.4f} mm2;  copper added (in D2, not in D1): {added.area:.4f} mm2;  symmetric difference {removed.area + added.area:.4f} mm2")
res = {"area_d1": g1.area, "area_d2": g2.area, "removed_mm2": removed.area, "added_mm2": added.area, "outside": {}}
for tag, g in (("removed", removed), ("added", added)):
    inside, outside = g.intersection(zone), g.difference(zone)
    # thickness of what lies outside the reroute zone: largest t for which an erosion by t still leaves something
    thick = 0.0
    for t in (0.0005, 0.001, 0.002, 0.003, 0.004, 0.005, 0.006, 0.0075, 0.010, 0.015, 0.02, 0.03, 0.05):
        if outside.buffer(-t).area > 1e-9:
            thick = t
        else:
            break
    pieces = sorted(C.polys(outside), key=lambda p: -p.area)
    print(f"\n{tag}: {inside.area:.4f} mm2 inside the reroute neighbourhood, {outside.area:.4f} mm2 elsewhere in {len(pieces)} pieces")
    print(f"   elsewhere: every piece disappears when eroded by more than {thick*1000:.1f} um per side (i.e. no edge moved by more than about {2*thick*1000:.0f} um);")
    for p in pieces[:6]:
        b = p.bounds
        print(f"      piece area {p.area:.5f} mm2, top-view x {b[0]:.3f}..{b[2]:.3f} y {34-b[3]:.3f}..{34-b[1]:.3f}")
    res["outside"][tag] = {"area_mm2": outside.area, "pieces": len(pieces), "max_half_thickness_mm": thick,
                           "inside_area_mm2": inside.area}
# how far did copper edges move away from the two places where copper really changed?
TP4 = box(4.6, 34 - 25.4, 6.5, 34 - 23.6)          # the ground-fill patch below TP4 (top view x 4.6..6.5, y 23.6..25.4)


def sample(boundary, step=0.02):
    pts = []
    for ls in (boundary.geoms if hasattr(boundary, "geoms") else [boundary]):
        n = max(2, int(ls.length / step) + 1)
        pts += [ls.interpolate(i / n, normalized=True) for i in range(n + 1)]
    return pts


b1, b2 = g1.boundary, g2.boundary
fwd = [(b1.distance(p), p) for p in sample(b2) if not zone.contains(p) and not TP4.contains(p)]
rev = [(b2.distance(p), p) for p in sample(b1) if not zone.contains(p) and not TP4.contains(p)]
dmax, pmax = max(fwd, key=lambda t: t[0])
rmax, qmax = max(rev, key=lambda t: t[0])
print(f"\ncopper edges away from the reroute neighbourhood and the TP4 patch, sampled every 0.02 mm ({len(fwd)} + {len(rev)} points):")
print(f"   largest D2-edge to D1-edge distance {dmax*1000:.1f} um at {C.top(pmax.x, pmax.y)}; largest D1-edge to D2-edge distance {rmax*1000:.1f} um at {C.top(qmax.x, qmax.y)}")
print(f"   points that moved more than 20 um: {sum(d > 0.02 for d, _ in fwd)} of {len(fwd)}; more than 40 um: {sum(d > 0.04 for d, _ in fwd)}")
res["max_edge_shift_elsewhere_mm"] = max(dmax, rmax)
tp_added = added.intersection(TP4)
print(f"TP4 patch: {tp_added.area:.4f} mm2 of ground fill added, top-view x {tp_added.bounds[0]:.2f}..{tp_added.bounds[2]:.2f}, y {34-tp_added.bounds[3]:.2f}..{34-tp_added.bounds[1]:.2f}; removed there {removed.intersection(TP4).area:.4f} mm2")
res["tp4_patch_added_mm2"] = tp_added.area
# non-zone objects: pads, tracks other than the changed LR ones
sig = lambda o: (o.kind, o.ap, C.net_of(o) or "", C.pad_of(o) or "", tuple(round(v, 4) for v in o.geom.bounds))
s1 = sorted(sig(o) for o in o1 if o.kind != "region")
s2 = sorted(sig(o) for o in o2 if o.kind != "region")
only1 = [s for s in s1 if s not in s2]; only2 = [s for s in s2 if s not in s1]
print(f"\npads and tracks (everything except zone regions): D1 {len(s1)}, D2 {len(s2)}; only in D1 {len(only1)}, only in D2 {len(only2)}")
for s in only1: print("   only D1:", s[:4], "bounds(U)", s[4])
for s in only2: print("   only D2:", s[:4], "bounds(U)", s[4])
res["non_zone_only_d1"] = len(only1); res["non_zone_only_d2"] = len(only2)
json.dump(res, open(out_json, "w"), indent=1)
