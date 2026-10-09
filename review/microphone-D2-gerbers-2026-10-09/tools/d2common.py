"""Shared loaders for the D2 microphone Gerber review.

Reuses the independent readers written for the D1 production-file review
(`review/microphone-production-2026-10-09/tools/camgeo.py`).  Everything is returned in the
unit frame U: mm, origin at the board's bottom-left corner, Y up.  `top()` converts a point to
the top-view board coordinates used in the reports (X right, Y down).
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "microphone-production-2026-10-09", "tools"))
import camgeo as cg  # noqa: E402
from shapely import affinity  # noqa: E402
from shapely.geometry import box  # noqa: E402

UNIT = box(0, 0, cg.BOARD_W, cg.BOARD_H)
SUFFIX = {
    "F_Cu": "F_Cu.gtl", "B_Cu": "B_Cu.gbl", "F_Mask": "F_Mask.gts", "B_Mask": "B_Mask.gbs",
    "F_Silk": "F_Silkscreen.gto", "B_Silk": "B_Silkscreen.gbo", "F_Paste": "F_Paste.gtp",
    "B_Paste": "B_Paste.gbp", "Edge": "Edge_Cuts.gm1",
}
AXIS_TOP = (14.68, 23.00)            # acoustic axis, top view
AXIS_U = (14.68, cg.BOARD_H - 23.00)


def _xf(objs):
    for o in objs:
        if o.geom is not None:
            o.geom = affinity.translate(o.geom, 0.0, cg.BOARD_H)
        if o.pos is not None:
            o.pos = (o.pos[0], o.pos[1] + cg.BOARD_H)
        if "pts" in o.extra:
            o.extra["pts"] = tuple((p[0], p[1] + cg.BOARD_H) for p in o.extra["pts"])
    return objs


def find(dirname, suffix):
    hits = [f for f in os.listdir(dirname) if f.endswith(suffix)]
    if len(hits) != 1:
        raise SystemExit(f"expected exactly one *{suffix} in {dirname}, found {hits}")
    return os.path.join(dirname, hits[0])


def layer(dirname, key):
    objs, info = cg.read_gerber(find(dirname, SUFFIX[key]))
    return _xf(objs)


def drills(dirname, which):
    """which = 'PTH' or 'NPTH' -> list of Obj in frame U."""
    return _xf(cg.read_excellon(find(dirname, f"-{which}.drl")))


def top(x, y):
    return (round(x, 4), round(cg.BOARD_H - y, 4))


def net_of(o):
    n = o.attrs.get(".N")
    return n[0] if n else None


def pad_of(o):
    p = o.attrs.get(".P")
    return f"{p[0]}.{p[1]}" if p else None


def polys(g):
    if g is None or g.is_empty:
        return []
    if g.geom_type == "Polygon":
        return [g]
    return [p for p in g.geoms if p.geom_type == "Polygon" and not p.is_empty]
