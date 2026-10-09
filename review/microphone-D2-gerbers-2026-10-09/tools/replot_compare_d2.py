"""Compare a fresh official-KiCad plot of the D2 source board with the D2 release files.

    replot_compare_d2.py RELEASE_DIR REPLOT_DIR
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d2common as C

rel, new = sys.argv[1:3]
VOLATILE = (b"%TF.CreationDate", b"G04 Created by", b"%TF.ProjectId", b"; DRILL file", b"; #@! TF.CreationDate")


def strip(b):
    return [l for l in b.replace(b"\r\n", b"\n").split(b"\n") if not l.startswith(VOLATILE)]


ok = True
for suf in list(C.SUFFIX.values()) + ["-PTH.drl", "-NPTH.drl"]:
    a, b = C.find(rel, suf), C.find(new, suf)
    la, lb = strip(open(a, "rb").read()), strip(open(b, "rb").read())
    same = la == lb
    ok &= same
    print(f"{os.path.basename(a):34} {len(la):5d} data lines; identical to the fresh plot apart from date/project headers: {same}")
print("ALL IDENTICAL" if ok else "DIFFERENCES FOUND")
