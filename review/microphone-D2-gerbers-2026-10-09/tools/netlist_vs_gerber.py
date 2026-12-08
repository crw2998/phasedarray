"""Schematic intent against the copper: compare the netlist exported from the D2 schematic with the
pad-to-net attributes embedded in the D2 copper Gerbers.

    netlist_vs_gerber.py NETLIST RELEASE_DIR
"""
import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d2common as C

net_path, rel = sys.argv[1:3]
t = open(net_path).read()
sch = {}
for m in re.finditer(r'\(net\s+\(code\s+"?\d+"?\)\s+\(name\s+"([^"]*)"\)(.*?)(?=\(net\s+\(code|\Z)', t, re.S):
    name, body = m.group(1), m.group(2)
    for n in re.finditer(r'\(node\s+\(ref\s+"([^"]+)"\)\s+\(pin\s+"([^"]+)"\)', body):
        sch[(n.group(1), n.group(2))] = name
print(f"schematic netlist: {len(sch)} pins on {len(set(sch.values()))} nets")
for name in sorted(set(sch.values())):
    print(f"   {name:<18} " + ", ".join(sorted(f"{r}.{p}" for (r, p), n in sch.items() if n == name)))
ger = {}
for key in ("F_Cu", "B_Cu"):
    for o in C.layer(rel, key):
        p = o.attrs.get(".P")
        if p and o.kind == "flash":
            ger.setdefault((p[0], p[1]), set()).add(C.net_of(o) or "")
print(f"\nGerber pad attributes: {len(ger)} pins")
bad = 0
for k in sorted(set(sch) | set(ger)):
    s, g = sch.get(k), ger.get(k)
    if s is None:
        if g == {""}:
            continue            # copper-only features without a net (fiducials)
        tag = "only on the board"
        if all(k[0].startswith(pfx) for pfx in ("TP",)) or k[0].startswith(("TP", "FID", "H")):
            tag += " (test point / fiducial / hole: no schematic symbol)"
        print(f"   {k[0]}.{k[1]:<3} {sorted(g)}  {tag}")
        continue
    if g is None:
        print(f"   {k[0]}.{k[1]:<3} in the schematic on {s}, NO PAD in the copper Gerbers"); bad += 1
    elif g != {s}:
        print(f"   {k[0]}.{k[1]:<3} schematic {s!r} but copper says {sorted(g)}"); bad += 1
print(f"\npins whose copper net differs from the schematic: {bad}")
lr = sorted(f"{r}.{p}" for (r, p), n in sch.items() if n == "Net-(J1-LR)")
print("Net-(J1-LR) in the schematic:", lr)
