"""Cross-check camgeo.read_gerber against the independent gerbonara library."""
import sys, os, json, warnings
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg
from shapely.geometry import Polygon
from shapely.ops import unary_union
from gerbonara import GerberFile
from gerbonara.utils import MM
from gerbonara.graphic_primitives import ArcPoly
warnings.filterwarnings("ignore")

def gerbonara_geom(path):
    image, batch, bd = None, [], None
    def flush():
        nonlocal image, batch
        if not batch: return
        u = unary_union(batch)
        if bd: image = u if image is None else image.union(u)
        elif image is not None: image = image.difference(u)
        batch = []
    for obj in GerberFile.open(path).objects:
        for p in obj.to_primitives(unit=MM):
            poly = p if isinstance(p, ArcPoly) else p.to_arc_poly()
            xy = poly.approximate_arcs(max_error=0.0002).outline
            if len(xy) < 3: continue
            s = Polygon(xy)
            if not s.is_valid: s = s.buffer(0)
            if bd is None or p.polarity_dark != bd:
                flush(); bd = p.polarity_dark
            batch.append(s)
    flush()
    return image if image is not None else Polygon()

def max_dev(a, b):
    """smallest tolerance (mm) at which each geometry lies inside the other grown by it"""
    for t in (0.0002, 0.0005, 0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.5):
        if a.difference(b.buffer(t)).area < 1e-9 and b.difference(a.buffer(t)).area < 1e-9:
            return t
    return float('inf')

out = {}
for path in sys.argv[1:]:
    name = os.path.basename(path)
    try:
        mine = cg.paint(cg.read_gerber(path)[0])
        theirs = gerbonara_geom(path)
        r = {"area_camgeo": round(mine.area, 5), "area_gerbonara": round(theirs.area, 5),
             "symdiff_area": round(mine.symmetric_difference(theirs).area, 6), "agree_within_mm": max_dev(mine, theirs)}
    except Exception as e:
        r = {"error": repr(e)[:200]}
    out[name] = r
    print(f"{name:34} {r}")
