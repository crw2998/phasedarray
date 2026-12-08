"""Internal consistency of the supplier package.

1. Every source Gerber/drill JLC stored inside the .ddw job archive (orig/src) vs the released ZIP entries (bytes).
2. Final CAM Gerbers in ok/ (whole 70x70 panel) vs the ODB++ job in the .tgz (edit step placed by the set
   step-repeat, plus set-level features), layer by layer, as painted geometry.
"""
import sys, os, hashlib, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg
from shapely import affinity
orig_dir, ok_dir, job, ddw_dir, out_json = sys.argv[1:6]
res = {"ddw_orig_src_vs_release": {}, "ok_gerber_vs_odb_job": {}}
print("== .ddw orig/src copies vs released ZIP entries")
src = os.path.join(ddw_dir, "orig", "src")
for f in sorted(os.listdir(src)):
    a = hashlib.sha256(open(os.path.join(src, f), "rb").read()).hexdigest()
    p = os.path.join(orig_dir, f)
    b = hashlib.sha256(open(p, "rb").read()).hexdigest() if os.path.exists(p) else None
    res["ddw_orig_src_vs_release"][f] = a == b
    print(f"   {f:34} {'IDENTICAL' if a == b else 'DIFFERENT'}")
missing = sorted(set(os.listdir(orig_dir)) - set(os.listdir(src)))
print("   release entries not present in .ddw orig/src:", missing)
res["release_entries_absent_from_ddw_src"] = missing

def dev(a, b):
    for t in (0.0005, 0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1):
        if a.difference(b.buffer(t)).area < 1e-8 and b.difference(a.buffer(t)).area < 1e-8:
            return t
    return None

# step-repeat from the set step header
hdr = open(os.path.join(job, "steps", "set", "stephdr")).read()
import re
sr = dict(re.findall(r"^\s*(X|Y|DX|DY|NX|NY|ANGLE|MIRROR|NAME)=(\S+)", hdr.split("STEP-REPEAT")[1], re.M))
res["set_step_repeat"] = sr
print("\n== set step-repeat:", sr, f"-> offset {float(sr['X'])*25.4:.4f}, {float(sr['Y'])*25.4:.4f} mm")
dx, dy = float(sr["X"]) * 25.4, float(sr["Y"]) * 25.4
assert sr["NX"] == "1" and sr["NY"] == "1" and sr["ANGLE"] == "0" and sr["MIRROR"] == "NO"
print("\n== ok/ Gerbers (full panel) vs ODB++ edit step placed at the step-repeat offset + set-level features")
for layer in ("tl", "bl", "ts", "bs", "to", "bo", "drl", "ko", "sk", "qrt", "qrb"):
    G = cg.paint(cg.read_gerber(os.path.join(ok_dir, layer))[0])
    e = [o for o in cg.read_odb(job, "edit", layer) if o.kind != "text"]
    s = [o for o in cg.read_odb(job, "set", layer) if o.kind != "text"]
    for o in e:
        o.geom = affinity.translate(o.geom, dx, dy)
    O = cg.paint(e + s)
    d = dev(G, O)
    res["ok_gerber_vs_odb_job"][layer] = {"gerber_area": round(G.area, 4), "odb_area": round(O.area, 4), "agree_within_mm": d}
    print(f"   {layer:4} Gerber area {G.area:10.4f}  ODB area {O.area:10.4f}  agree within {d} mm")
json.dump(res, open(out_json, "w"), indent=1)
