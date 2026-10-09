"""Summarise the official-KiCad DRC runs on the released board and on the scratch variants."""
import sys, os, json, re, collections
d = sys.argv[1]
def load(n): return json.load(open(os.path.join(d, n)))
def line(v): return f"{v['severity']} {v['type']}: {v['description']}  [" + " | ".join(f"{i['description']} @ ({i['pos']['x']:.3f}, {i['pos']['y']:.3f})" for i in v["items"]) + "]"
r = load("released-board.json")
print(f"KiCad {r['kicad_version']} DRC, released cad/kicad9-pcb/module/mic-module.kicad_pcb (scratch copy, strict flags): {len(r['violations'])} violations, {len(r['unconnected_items'])} unconnected")
for name, title in (("variant-A-radial-stub-into-ring.json", "variant A: released board + one Net-(J1-LR) stub drawn radially into the ring copper"),
                    ("variant-C-ring-as-filled-polygon.json", "variant C: released board, MK1 pad 5 ring re-expressed as a filled polygon R0.60-1.04 (no copper moved)")):
    v = load(name)
    print(f"\n{title}: {len(v['violations'])} violations")
    for x in v["violations"]: print("   " + line(x))
print("\nprobe series: one 0.2 mm wide, 0.06 mm long Net-(J1-LR) stub tangent to the ring at a chosen centre-line radius")
print("true ring copper spans R 0.60..1.04; netclass clearance 0.15 mm")
print(f"{'centre-line R':>13} {'stub edge R':>11} {'true gap':>9} | DRC result against MK1 pad 5")
for f in sorted(os.listdir(d)):
    m = re.fullmatch(r"probe-centreline-R([\d\.]+)\.json", f)
    if not m: continue
    rc = float(m.group(1)); v = load(f)
    hits = [x for x in v["violations"] if any("Pad 5" in i["description"] for i in x["items"]) and any("Track" in i["description"] and "0.06" in i["description"] for i in x["items"])]
    desc = "; ".join(sorted({f"{x['type']}: {x['description']}" for x in hits})) or "no violation reported"
    print(f"{rc:13.2f} {rc - 0.1:11.2f} {rc - 0.1 - 1.04:+9.2f} | {desc}")
