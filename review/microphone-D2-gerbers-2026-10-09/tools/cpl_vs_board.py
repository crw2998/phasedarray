"""Assembly files in the D2 folder against the D2 board and against the files reviewed for D1.

    cpl_vs_board.py REPO_ROOT
"""
import sys, os, re, csv, hashlib
root = sys.argv[1]
sha = lambda p: hashlib.sha256(open(os.path.join(root, p), "rb").read()).hexdigest()
pairs = [("jlcpcb/module-D2/jlc-smt-bom.csv", "jlcpcb/E4-D1/module/jlc-smt-bom.csv", "released D1 BOM"),
         ("jlcpcb/module-D2/jlc-smt-cpl.csv", "review/jlc-placement/candidate/module/jlc-smt-cpl.csv", "supplier-corrected CPL from the placement review")]
for a, b, what in pairs:
    print(f"{a}: {'byte-identical to' if sha(a) == sha(b) else 'DIFFERS from'} the {what} ({b})")
t = open(os.path.join(root, "cad/kicad9-pcb/module-D2/mic-module.kicad_pcb")).read()
fps = {}
for m in re.finditer(r'^\t\(footprint "([^"]+)"\n(.*?)^\t\)\n', t, re.M | re.S):
    body = m.group(2)
    at = re.search(r'^\t\t\(at ([\-\d\.]+) ([\-\d\.]+)(?: ([\-\d\.]+))?\)', body, re.M)
    ref = re.search(r'\(property "Reference" "([^"]+)"', body).group(1)
    layer = re.search(r'^\t\t\(layer "([^"]+)"\)', body, re.M).group(1)
    attr = re.search(r'^\t\t\(attr ([^\)]*)\)', body, re.M)
    fps[ref] = (float(at.group(1)), float(at.group(2)), float(at.group(3) or 0), layer, attr.group(1) if attr else "", m.group(1))
bom = {r["Designator"]: r for r in csv.DictReader(open(os.path.join(root, "jlcpcb/module-D2/jlc-smt-bom.csv")))}
cpl = {r["Designator"]: r for r in csv.DictReader(open(os.path.join(root, "jlcpcb/module-D2/jlc-smt-cpl.csv")))}
print(f"\nBOM lines {len(bom)}, CPL lines {len(cpl)}, same designators: {sorted(bom) == sorted(cpl)}")
print(f"{'ref':<4} {'board x':>8} {'board y':>8} {'rot':>5}   {'CPL x':>10} {'CPL -y':>8} {'rot':>5}   offset (mm)   part")
for ref in sorted(cpl):
    x, y, rot, layer, attr, fp = fps[ref]
    cx = float(cpl[ref]["Mid X"].replace("mm", "")); cy = -float(cpl[ref]["Mid Y"].replace("mm", "")); crot = float(cpl[ref]["Rotation"])
    note = "" if (abs(cx - x) < 1e-6 and abs(cy - y) < 1e-6 and abs((crot - rot) % 360) < 1e-6) else "  <- differs from the footprint origin (supplier library datum, see placement review)"
    print(f"{ref:<4} {x:8.3f} {y:8.3f} {rot:5.0f}   {cx:10.6f} {cy:8.3f} {crot:5.0f}   ({cx-x:+.6f}, {cy-y:+.6f})   {bom[ref]['LCSC Part #']} {bom[ref]['Manufacturer Part Number']}{note}")
others = sorted(r for r in fps if r not in cpl)
print("\nfootprints on the board that are not in the CPL:", ", ".join(f"{r} ({fps[r][5].split(':')[-1]})" for r in others))
