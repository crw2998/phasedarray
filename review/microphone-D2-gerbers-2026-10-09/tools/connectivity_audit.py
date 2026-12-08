"""Copper connectivity audit of a KiCad Gerber release, independent of any DRC engine.

    connectivity_audit.py RELEASE_DIR OUT_JSON [LABEL]

Net membership of each pad comes from the X2 attributes (.P/.N) in the copper Gerbers.  Connectivity
is derived only from the painted copper image of each layer plus the plated holes of the PTH drill
file.  The audit is repeated on grown copper (over-size / under-etch, as JLC's +15 um line
compensation does) and on thinned copper (over-etch), to show how much margin the result has.
"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d2common as C
cg = C.cg

rel, out_json = sys.argv[1:3]
label = sys.argv[3] if len(sys.argv) > 3 else os.path.basename(rel)


class UF:
    def __init__(s): s.p = {}
    def find(s, a):
        s.p.setdefault(a, a)
        while s.p[a] != a:
            s.p[a] = s.p[s.p[a]]; a = s.p[a]
        return a
    def union(s, a, b): s.p[s.find(a)] = s.find(b)


objs = {k: C.layer(rel, k) for k in ("F_Cu", "B_Cu")}
plated = [o.geom for o in C.drills(rel, "PTH")]
pads = []
for k, lst in objs.items():
    for o in lst:
        if o.kind == "flash" and ".P" in o.attrs and ".N" in o.attrs:
            pads.append({"layer": k, "name": C.pad_of(o), "net": C.net_of(o), "geom": o.geom})
base = {k: cg.paint(v) for k, v in objs.items()}
print(f"{label}: {len(pads)} pad flashes with net attributes, {len({p['name'] for p in pads})} distinct pins, {len(plated)} plated holes")


def audit(tag, grow):
    img = {k: (g.buffer(grow, join_style="round") if grow else g) for k, g in base.items()}
    isl = {k: C.polys(g) for k, g in img.items()}
    uf = UF()

    def islands_at(layer, geom):
        return [i for i, p in enumerate(isl[layer]) if p.intersects(geom) and p.intersection(geom).area > 1e-9]

    for h in plated:                       # a plated barrel joins whatever copper touches its annulus
        nodes = [(k, i) for k in isl for i in islands_at(k, h.buffer(0.12))]
        for n in nodes[1:]:
            uf.union(nodes[0], n)
    group_nets, net_groups, lost = {}, {}, []
    for p in pads:
        core = p["geom"].buffer(-0.02)
        core = core if core.area > 0 else p["geom"]
        hit = islands_at(p["layer"], core)
        if not hit:
            lost.append(p["name"]); continue
        for i in hit:
            g = uf.find((p["layer"], i))
            if p["net"]:
                group_nets.setdefault(g, {}).setdefault(p["net"], set()).add(p["name"])
                net_groups.setdefault(p["net"], set()).add(g)
    shorts = [{"nets": sorted(d), "pins": {n: sorted(v) for n, v in d.items()}} for d in group_nets.values() if len(d) > 1]
    opens = {n: len(g) for n, g in net_groups.items() if len(g) > 1}
    # copper islands that carry no pad at all and are not joined to a padded group by a plated hole
    padded = set(group_nets)
    floating = []
    for k in isl:
        for i, p in enumerate(isl[k]):
            if uf.find((k, i)) not in padded:
                c = p.representative_point()
                floating.append({"layer": k, "area_mm2": round(p.area, 5), "at_top_view": C.top(c.x, c.y)})
    r = {"growth_per_edge_mm": grow, "top_islands": len(isl["F_Cu"]), "bottom_islands": len(isl["B_Cu"]),
         "nets": len(net_groups), "shorts": shorts, "open_nets": opens, "pads_without_copper": sorted(set(lost)),
         "islands_without_any_net_pad": floating}
    s = "; ".join("+".join(x["nets"]) for x in shorts) or "none"
    print(f"  {tag:<46} islands {len(isl['F_Cu']):>2}/{len(isl['B_Cu']):<2} nets {len(net_groups)}  shorts: {s:<34} opens: {opens or 'none'}  lost pads: {sorted(set(lost)) or 'none'}")
    return r


res = {"label": label, "pads": len(pads), "plated_holes": len(plated), "runs": []}
res["runs"].append(audit("as drawn", 0.0))
for g in (0.0075, 0.015, 0.025, 0.040, 0.050, 0.060, 0.070, 0.074, 0.076, 0.080):
    res["runs"].append(audit(f"copper grown {g*1000:.1f} um per edge", g))
for g in (-0.025, -0.040, -0.050, -0.060, -0.070, -0.074, -0.076, -0.090, -0.099, -0.101):
    res["runs"].append(audit(f"copper thinned {-g*1000:.1f} um per edge", g))
base_run = res["runs"][0]
print("  islands with no net pad (as drawn):", base_run["islands_without_any_net_pad"] or "none")
for s in base_run["shorts"]:
    print("  SHORT as drawn:", s["nets"])
    for n, v in s["pins"].items():
        print(f"      {n}: {', '.join(v)}")
first_short = next((r["growth_per_edge_mm"] for r in res["runs"] if r["growth_per_edge_mm"] > 0 and r["shorts"]), None)
first_open = next((r["growth_per_edge_mm"] for r in res["runs"] if r["growth_per_edge_mm"] < 0 and (r["open_nets"] or r["pads_without_copper"])), None)
res["first_growth_with_short_mm"] = first_short
res["first_thinning_with_open_mm"] = first_open
print(f"  first growth step that creates a short: {first_short}   first thinning step that opens a net: {first_open}")
json.dump(res, open(out_json, "w"), indent=1)
