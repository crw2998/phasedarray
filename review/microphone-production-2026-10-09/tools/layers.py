"""Load every representation of every layer into the common unit frame U (mm, origin unit bottom-left, Y up)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg
from shapely.geometry import box
from shapely import affinity

UNIT = box(0, 0, cg.BOARD_W, cg.BOARD_H)

# layer key -> (KiCad release file suffix, JLC name)
LAYERS = {
    "F_Cu": ("F_Cu.gtl", "tl"), "B_Cu": ("B_Cu.gbl", "bl"),
    "F_Mask": ("F_Mask.gts", "ts"), "B_Mask": ("B_Mask.gbs", "bs"),
    "F_Silk": ("F_Silkscreen.gto", "to"), "B_Silk": ("B_Silkscreen.gbo", "bo"),
    "F_Paste": ("F_Paste.gtp", "gtp"), "B_Paste": ("B_Paste.gbp", "gbp"),
}

def _xf(objs, dx, dy):
    for o in objs:
        if o.geom is not None:
            o.geom = affinity.translate(o.geom, dx, dy)
        if o.pos is not None:
            o.pos = (o.pos[0] + dx, o.pos[1] + dy)
        if "pts" in o.extra:
            o.extra["pts"] = tuple((p[0] + dx, p[1] + dy) for p in o.extra["pts"])
    return objs

def release(orig_dir, key):
    objs, info = cg.read_gerber(os.path.join(orig_dir, "mic-module-D1-" + LAYERS[key][0]))
    return _xf(objs, 0.0, cg.BOARD_H)

def cam_gerber(ok_dir, key):
    p = os.path.join(ok_dir, LAYERS[key][1])
    if not os.path.exists(p):
        return None
    objs, info = cg.read_gerber(p)
    return _xf(objs, -cg.PANEL_DX, -cg.PANEL_DY)

def odb(job, step, key_or_layer):
    layer = LAYERS[key_or_layer][1] if key_or_layer in LAYERS else key_or_layer
    objs = cg.read_odb(job, step, layer)
    if step == "set":
        _xf(objs, -cg.PANEL_DX, -cg.PANEL_DY)
    return objs

def top(x, y):
    return (round(x, 4), round(cg.BOARD_H - y, 4))
