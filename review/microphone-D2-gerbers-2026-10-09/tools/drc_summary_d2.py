"""Summarise the official-KiCad DRC runs on the D2 board and on its scratch variants.

    drc_summary_d2.py KICAD_DRC_DIR
"""
import sys, os, json, re
d = sys.argv[1]
load = lambda n: json.load(open(os.path.join(d, n)))
TITLES = [("d2-board.json", "D2 board as committed (cad/kicad9-pcb/module-D2), strict flags"),
          ("d2-ring-as-filled-polygon.json", "scratch variant: MK1 pad 5 ring written as a filled polygon R0.60-1.04, no copper moved"),
          ("d2-ring-as-filled-polygon-probe-0.32mm.json", "same variant plus a probe rule demanding 0.32 mm between Net-(J1-LR) and GND, to read back what KiCad measures"),
          ("d2-board-probe-0.32mm.json", "D2 board as committed plus the same probe rule (shows the blind spot that remains in the production footprint)")]
for name, title in TITLES:
    r = load(name)
    v = r["violations"]
    print(f"\n{title}\n   KiCad {r['kicad_version']}: {len(v)} violations, {len(r['unconnected_items'])} unconnected items")
    kinds = {}
    for x in v:
        kinds.setdefault((x["severity"], x["type"]), []).append(x)
    for (sev, typ), xs in sorted(kinds.items()):
        print(f"   {len(xs)} x {sev} {typ}")
    ring = []
    for x in v:
        items = [i["description"] for i in x["items"]]
        if any("Pad 5 [GND] of MK1" in i for i in items):
            m = re.search(r"actual ([\d\.]+) mm", x["description"])
            other = next(i for i in items if "Pad 5 [GND] of MK1" not in i)
            ring.append((float(m.group(1)) if m else None, other))
    for actual, other in sorted(ring, key=lambda t: (t[0] is None, t[0])):
        print(f"      against the ground ring: {other}: KiCad measures {actual:.4f} mm")
    if "probe" in name and not any("Track" in o for _, o in ring):
        print("      no LR track is reported against the ground ring: the stroked-circle ring is still measured as a zero-width circle for tracks")
