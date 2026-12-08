"""Compare a fresh official-KiCad plot of the hash-pinned source board with the released Gerber ZIP contents."""
import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg
rel_dir, new_dir = sys.argv[1:3]
pairs = {"F_Cu.gtl": "F_Cu.gbr", "B_Cu.gbl": "B_Cu.gbr", "F_Mask.gts": "F_Mask.gbr", "B_Mask.gbs": "B_Mask.gbr",
         "F_Paste.gtp": "F_Paste.gbr", "B_Paste.gbp": "B_Paste.gbr", "F_Silkscreen.gto": "F_Silkscreen.gbr",
         "B_Silkscreen.gbo": "B_Silkscreen.gbr", "Edge_Cuts.gm1": "Edge_Cuts.gbr"}
def strip(b):  # drop comment/date/attribute lines that legitimately differ between runs
    return b"\n".join(l for l in b.replace(b"\r\n", b"\n").split(b"\n") if not (l.startswith(b"%TF.CreationDate") or l.startswith(b"G04 Created by") or l.startswith(b"%TF.ProjectId") or l.startswith(b"; DRILL file") or l.startswith(b"; #@! TF.CreationDate")))
for a, b in pairs.items():
    pa = os.path.join(rel_dir, "mic-module-D1-" + a); pb = os.path.join(new_dir, "mic-module-" + b)
    A, B = cg.paint(cg.read_gerber(pa)[0]), cg.paint(cg.read_gerber(pb)[0])
    same_text = strip(open(pa, "rb").read()) == strip(open(pb, "rb").read())
    print(f"{a:20} release area {A.area:10.5f}  replot area {B.area:10.5f}  symdiff {A.symmetric_difference(B).area:.2e} mm2  data identical apart from date/project headers: {same_text}")
for a, b in {"PTH.drl": "PTH.drl", "NPTH.drl": "NPTH.drl"}.items():
    pa = os.path.join(rel_dir, "mic-module-D1-" + a); pb = os.path.join(new_dir, "mic-module-" + b)
    print(f"{a:20} drill data identical apart from date headers: {strip(open(pa,'rb').read()) == strip(open(pb,'rb').read())}")
