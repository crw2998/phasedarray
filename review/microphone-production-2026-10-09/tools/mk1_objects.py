"""List every drawn object within 2.2 mm of the acoustic axis, per layer and per data source."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg, layers as L
from shapely.geometry import Point
orig_dir, ok_dir, job = sys.argv[1:4]
AX = Point(14.68, cg.BOARD_H - 23.0)
zone = AX.buffer(2.6)
def show(tag, objs):
    print(f"--- {tag}")
    for i, o in enumerate(objs):
        if o.geom is None or not o.geom.intersects(zone): continue
        b = o.geom.bounds
        tb = [round(b[0],4), round(cg.BOARD_H-b[3],4), round(b[2],4), round(cg.BOARD_H-b[1],4)]
        pos = L.top(*o.pos) if o.pos else None
        a = {k: v for k, v in o.attrs.items() if k in ('.N', '.P', '.C', '.drill', '.vcut', '.silver_neckfill')}
        big = o.geom.area > 200
        print(f"  #{i:3} {o.kind:6} {'DARK ' if o.dark else 'CLEAR'} {o.ap[:44]:44} pos={pos} bbox_top={'(pour)' if big else tb} area={o.geom.area:.5f} {a if a else ''}")
for key in ("F_Cu", "F_Mask", "F_Paste", "B_Cu", "B_Mask"):
    print(f"\n================ {key}")
    show("release Gerber", L.release(orig_dir, key))
    show("JLC ODB edit step", L.odb(job, "edit", key))
