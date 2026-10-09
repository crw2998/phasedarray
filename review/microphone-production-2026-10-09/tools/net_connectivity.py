"""Copper connectivity audit: which schematic nets are physically joined in the copper images?

Net membership of every pad comes from the X2 attributes (.P/.N) embedded in the RELEASED
Gerbers.  Connectivity is then derived purely from painted copper geometry plus plated holes,
for (a) the released Gerbers and (b) JLC's final CAM Gerbers (ok/tl, ok/bl + plated tools of
the CAM drill layer).  No netlist or DRC engine is involved.
"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg, layers as L
from shapely.geometry import Point
from shapely import affinity

orig_dir, ok_dir, job, out_json = sys.argv[1:5]

def islands(g):
    return [g] if g.geom_type == "Polygon" else list(g.geoms)

class UF:
    def __init__(s): s.p = {}
    def find(s, a):
        s.p.setdefault(a, a)
        while s.p[a] != a:
            s.p[a] = s.p[s.p[a]]; a = s.p[a]
        return a
    def union(s, a, b): s.p[s.find(a)] = s.find(b)

# pads + nets from the released Gerbers (unit frame U)
pads = []
for key in ("F_Cu", "B_Cu"):
    for o in L.release(orig_dir, key):
        if o.kind == "flash" and ".P" in o.attrs and ".N" in o.attrs:
            pads.append({"layer": key, "ref": o.attrs[".P"][0], "pin": o.attrs[".P"][1], "net": o.attrs[".N"][0], "pos": o.pos, "geom": o.geom})
print(f"pads with net attributes in release Gerbers: {len(pads)} ({len({(p['ref'], p['pin']) for p in pads})} distinct pins)")

# plated holes
rel_plated = [affinity.translate(o.geom, 0, cg.BOARD_H) for o in cg.read_excellon(os.path.join(orig_dir, "mic-module-D1-PTH.drl"))]
tools = cg.read_odb_tools(job, "edit", "drl")
cam_plated = []
for o in cg.read_odb(job, "edit", "drl"):
    kind = {"0": "plated", "1": "non_plated", "2": "via"}[o.attrs[".drill"]]
    if kind != "non_plated":
        cam_plated.append(o.geom)
print(f"plated holes: release {len(rel_plated)}, JLC CAM {len(cam_plated)}")

def audit(tag, top, bot, plated):
    isl = {"F_Cu": islands(top), "B_Cu": islands(bot)}
    uf = UF()
    def island_of(layer, geom):
        best, area = None, 0.0
        for i, p in enumerate(isl[layer]):
            if p.intersects(geom):
                a = p.intersection(geom).area
                if a > area: best, area = i, a
        return best
    for h in plated:
        ring = h.buffer(0.12)
        a, b = island_of("F_Cu", ring), island_of("B_Cu", ring)
        if a is not None and b is not None:
            uf.union(("F_Cu", a), ("B_Cu", b))
    net_groups, group_nets, lost = {}, {}, []
    for p in pads:
        i = island_of(p["layer"], p["geom"].buffer(-0.02) if p["geom"].buffer(-0.02).area > 0 else p["geom"])
        if i is None:
            lost.append(f"{p['ref']}.{p['pin']}"); continue
        g = uf.find((p["layer"], i))
        net_groups.setdefault(p["net"], set()).add(g)
        group_nets.setdefault(g, {}).setdefault(p["net"], set()).add(f"{p['ref']}.{p['pin']}")
    no_net = sorted(v for d in group_nets.values() for n, pins in d.items() if n == "" for v in pins)
    for d in group_nets.values():
        d.pop("", None)
    net_groups.pop("", None)
    opens = {n: len(gs) for n, gs in net_groups.items() if len(gs) > 1}
    shorts = [{"nets": sorted(d), "pins": {n: sorted(v) for n, v in d.items()}} for d in group_nets.values() if len(d) > 1]
    print(f"\n=== {tag}: {len(isl['F_Cu'])} top islands, {len(isl['B_Cu'])} bottom islands, {len(net_groups)} nets")
    print("   pads with no copper under them:", lost or "none")
    print("   pads that carry no net by design (local fiducials), ignored:", no_net or "none")
    print("   OPEN nets (pads of one net in separate copper groups):", opens or "none")
    if shorts:
        for s in shorts:
            print("   SHORT: copper group joins nets", s["nets"])
            for n, v in s["pins"].items(): print(f"        {n}: {', '.join(v)}")
    else:
        print("   SHORTS: none")
    return {"top_islands": len(isl["F_Cu"]), "bottom_islands": len(isl["B_Cu"]), "nets": sorted(net_groups), "open_nets": opens, "shorts": shorts, "pads_without_copper": lost}

res = {}
relT, relB = cg.paint(L.release(orig_dir, "F_Cu")), cg.paint(L.release(orig_dir, "B_Cu"))
res["release_gerbers"] = audit("RELEASED Gerbers (jlc-gerbers.zip)", relT, relB, rel_plated)
camT = cg.paint(L.cam_gerber(ok_dir, "F_Cu")).intersection(L.UNIT.buffer(0.5))
camB = cg.paint(L.cam_gerber(ok_dir, "B_Cu")).intersection(L.UNIT.buffer(0.5))
res["jlc_final_cam_gerbers"] = audit("JLC FINAL CAM Gerbers (ok/tl, ok/bl)", camT, camB, cam_plated)
odbT, odbB = cg.paint(L.odb(job, "edit", "F_Cu")), cg.paint(L.odb(job, "edit", "B_Cu"))
res["jlc_final_odb_edit_step"] = audit("JLC FINAL ODB++ edit step (independent reader)", odbT, odbB, cam_plated)

# control experiment: remove only the GND ring pad from the released top copper and re-audit
rel_objs = L.release(orig_dir, "F_Cu")
ring = [o for o in rel_objs if o.attrs.get(".P") == ("MK1", "5")][0]
ctrl = cg.paint([o for o in rel_objs if o is not ring])
pads_bak = pads
pads = [p for p in pads if not (p["ref"] == "MK1" and p["pin"] == "5")]
res["control_release_without_ring_pad"] = audit("CONTROL: released copper with the MK1 ring pad removed", ctrl, relB, rel_plated)
json.dump(res, open(out_json, "w"), indent=1)
