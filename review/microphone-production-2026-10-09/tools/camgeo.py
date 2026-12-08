"""Independent geometry readers for the D1 microphone production review.

Three readers, deliberately written from the format specifications instead of
reusing one library for everything, so that the comparisons in this review do
not rest on a single interpretation of the data:

  * read_gerber()   RS-274X (KiCad release files and JLC CAM output), incl.
                    aperture macros, regions, arcs, polarity and X2 object
                    attributes (.N net, .P pad, .C component)
  * read_odb()      ODB++ v6 layer `features` files incl. user-defined symbols
  * read_excellon() KiCad Excellon drill files incl. G85 routed slots

Every reader returns a list of Obj(kind, dark, geom, attrs, ...) with shapely
geometry in MILLIMETRES in the file's own coordinate system.  Nothing here
knows about panels or board frames; callers transform explicitly.

Unsupported / image-altering constructs raise instead of being skipped.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field

from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

IN = 25.4
MIL = 0.0254
QS = 64                     # quadrant segments for round shapes (256 / circle)
ARC_STEP = math.radians(1.0)  # max angular step when sampling arcs


@dataclass
class Obj:
    kind: str                 # flash | draw | arc | region | drill | slot | text
    dark: bool
    geom: object              # shapely geometry, mm, file coordinates
    attrs: dict = field(default_factory=dict)
    ap: str = ""              # aperture / symbol description
    pos: tuple | None = None  # flash/drill centre (mm)
    extra: dict = field(default_factory=dict)


# --------------------------------------------------------------------------
# small geometry helpers
# --------------------------------------------------------------------------
def circle(x, y, d):
    return Point(x, y).buffer(d / 2.0, quad_segs=QS)


def rect(x, y, w, h):
    return box(x - w / 2.0, y - h / 2.0, x + w / 2.0, y + h / 2.0)


def obround(x, y, w, h):
    if abs(w - h) < 1e-12:
        return circle(x, y, w)
    if w > h:
        seg = LineString([(x - (w - h) / 2.0, y), (x + (w - h) / 2.0, y)])
        return seg.buffer(h / 2.0, quad_segs=QS)
    seg = LineString([(x, y - (h - w) / 2.0), (x, y + (h - w) / 2.0)])
    return seg.buffer(w / 2.0, quad_segs=QS)


def roundrect(x, y, w, h, r):
    r = max(0.0, min(r, w / 2.0, h / 2.0))
    if r <= 0:
        return rect(x, y, w, h)
    return rect(x, y, w - 2 * r, h - 2 * r).buffer(r, quad_segs=QS)


def regular_polygon(x, y, d, n, rot_deg):
    pts = [(x + d / 2.0 * math.cos(math.radians(rot_deg) + 2 * math.pi * i / n),
            y + d / 2.0 * math.sin(math.radians(rot_deg) + 2 * math.pi * i / n)) for i in range(n)]
    return Polygon(pts)


def arc_points(xs, ys, xe, ye, xc, yc, clockwise):
    """Sample a circular arc start->end about centre. Full circle if start == end."""
    r = math.hypot(xs - xc, ys - yc)
    a0 = math.atan2(ys - yc, xs - xc)
    a1 = math.atan2(ye - yc, xe - xc)
    if clockwise:
        while a1 >= a0 - 1e-12:
            a1 -= 2 * math.pi
    else:
        while a1 <= a0 + 1e-12:
            a1 += 2 * math.pi
    n = max(2, int(math.ceil(abs(a1 - a0) / ARC_STEP)))
    pts = [(xc + r * math.cos(a0 + (a1 - a0) * i / n), yc + r * math.sin(a0 + (a1 - a0) * i / n))
           for i in range(n + 1)]
    pts[0] = (xs, ys)
    pts[-1] = (xe, ye)
    return pts


def clean(g):
    if g is None or g.is_empty:
        return g
    if not g.is_valid:
        g = g.buffer(0)
    return g


def paint(objs):
    """Apply dark/clear objects in file order; returns the final image geometry."""
    image = None
    batch, batch_dark = [], None

    def flush():
        nonlocal image, batch
        if not batch:
            return
        u = unary_union(batch)
        if batch_dark:
            image = u if image is None else image.union(u)
        elif image is not None:
            image = image.difference(u)
        batch = []

    for o in objs:
        if o.geom is None or o.geom.is_empty:
            continue
        if batch_dark is None or o.dark != batch_dark:
            flush()
            batch_dark = o.dark
        batch.append(clean(o.geom))
    flush()
    return clean(image) if image is not None else Polygon()


# --------------------------------------------------------------------------
# RS-274X
# --------------------------------------------------------------------------
class _Macro:
    def __init__(self, name, body):
        self.name, self.body = name, body

    @staticmethod
    def _eval(expr, var):
        e = expr.strip()
        e = re.sub(r"\$(\d+)", lambda m: repr(float(var.get(int(m.group(1)), 0.0))), e)
        e = e.replace("x", "*").replace("X", "*")
        if not re.fullmatch(r"[0-9eE\.\+\-\*/\(\) ]+", e):
            raise ValueError(f"unsupported macro expression {expr!r}")
        return float(eval(e, {"__builtins__": {}}, {}))

    def shape(self, params, scale):
        """Return shapely geometry for this macro at the origin (mm)."""
        var = {i + 1: p for i, p in enumerate(params)}
        geom = None

        def add(g, exposure):
            nonlocal geom
            g = clean(g)
            if exposure:
                geom = g if geom is None else geom.union(g)
            elif geom is not None:
                geom = geom.difference(g)

        for stmt in self.body:
            stmt = stmt.strip()
            if not stmt or stmt.startswith("0 ") or stmt == "0":
                continue
            m = re.fullmatch(r"\$(\d+)=(.*)", stmt)
            if m:
                var[int(m.group(1))] = self._eval(m.group(2), var)
                continue
            f = [self._eval(x, var) for x in stmt.split(",")]
            code = int(f[0])
            if code == 1:      # circle: exposure, diameter, cx, cy[, rot]
                rot = f[5] if len(f) > 5 else 0.0
                g = circle(f[3] * scale, f[4] * scale, f[2] * scale)
                add(affinity.rotate(g, rot, origin=(0, 0)), f[1] != 0)
            elif code == 4:    # outline: exposure, n, x0,y0 ... xn,yn, rot
                n = int(f[2])
                pts = [(f[3 + 2 * i] * scale, f[4 + 2 * i] * scale) for i in range(n + 1)]
                rot = f[3 + 2 * (n + 1)] if len(f) > 3 + 2 * (n + 1) else 0.0
                add(affinity.rotate(Polygon(pts), rot, origin=(0, 0)), f[1] != 0)
            elif code == 5:    # polygon: exposure, nverts, cx, cy, diameter, rot
                g = regular_polygon(f[3] * scale, f[4] * scale, f[5] * scale, int(f[2]), 0.0)
                add(affinity.rotate(g, f[6], origin=(0, 0)), f[1] != 0)
            elif code == 20:   # vector line: exposure, width, xs, ys, xe, ye, rot
                seg = LineString([(f[3] * scale, f[4] * scale), (f[5] * scale, f[6] * scale)])
                g = seg.buffer(f[2] * scale / 2.0, cap_style="flat")
                add(affinity.rotate(g, f[7], origin=(0, 0)), f[1] != 0)
            elif code == 21:   # centre line: exposure, w, h, cx, cy, rot
                g = rect(f[4] * scale, f[5] * scale, f[2] * scale, f[3] * scale)
                add(affinity.rotate(g, f[6], origin=(0, 0)), f[1] != 0)
            else:
                raise ValueError(f"unsupported macro primitive {code} in {self.name}")
        return geom if geom is not None else Polygon()


class _Aperture:
    def __init__(self, code, template, params, macros, scale):
        self.code, self.template, self.params = code, template, params
        self.desc = f"{template}," + "X".join(f"{p:g}" for p in params)
        p = [x * scale for x in params]
        self.diameter = None
        hole = None
        if template == "C":
            self.diameter = p[0]
            g = circle(0, 0, p[0])
            hole = p[1] if len(p) > 1 else None
        elif template == "R":
            g = rect(0, 0, p[0], p[1])
            hole = p[2] if len(p) > 2 else None
        elif template == "O":
            g = obround(0, 0, p[0], p[1])
            hole = p[2] if len(p) > 2 else None
        elif template == "P":
            g = regular_polygon(0, 0, p[0], int(params[1]), params[2] if len(params) > 2 else 0.0)
            hole = p[3] if len(p) > 3 else None
        elif template in macros:
            g = macros[template].shape(params, scale)
        else:
            raise ValueError(f"unknown aperture template {template}")
        if hole:
            g = g.difference(circle(0, 0, hole))
        self.geom = clean(g)


def read_gerber(path):
    """Parse an RS-274X file -> (objs, info). Coordinates in mm."""
    text = open(path, "r", encoding="latin-1").read()
    # tokenise into extended (%...%) blocks and plain data blocks
    tokens = []
    i = 0
    while i < len(text):
        if text[i] == "%":
            j = text.index("%", i + 1)
            tokens.append(("X", text[i + 1:j]))
            i = j + 1
        else:
            j = text.find("%", i)
            j = len(text) if j < 0 else j
            for blk in text[i:j].split("*"):
                blk = blk.strip()
                if blk:
                    tokens.append(("D", blk))
            i = j

    scale = None
    dec = None
    macros, aps = {}, {}
    objs = []
    info = {"file_attrs": {}, "units": None, "format": None, "apertures": {}}
    cur_ap = None
    x = y = 0.0
    interp = 1
    quadrant_multi = True
    dark = True
    in_region = False
    contour, contours = [], []
    oattr = {}

    def conv(s):
        neg = s.startswith("-")
        s = s.lstrip("+-")
        v = int(s) / (10 ** dec) if s else 0.0
        return (-v if neg else v) * scale

    def flush_contour():
        nonlocal contour
        if len(contour) >= 3:
            contours.append(contour)
        contour = []

    for kind, blk in tokens:
        if kind == "X":
            for st in [s.strip() for s in blk.split("*") if s.strip()]:
                if st.startswith("FS"):
                    m = re.fullmatch(r"FS([LT])([AI])X(\d)(\d)Y(\d)(\d)", st)
                    if not m or m.group(1) != "L" or m.group(2) != "A":
                        raise ValueError(f"unsupported format spec {st}")
                    dec = int(m.group(4))
                    info["format"] = st
                elif st.startswith("MO"):
                    scale = {"MM": 1.0, "IN": IN}[st[2:4]]
                    info["units"] = st[2:4]
                elif st.startswith("AM"):
                    name = st[2:]
                    body = [s.strip() for s in blk.split("*")[1:] if s.strip()]
                    macros[name] = _Macro(name, body)
                    break
                elif st.startswith("AD"):
                    m = re.fullmatch(r"ADD(\d+)([A-Za-z_\.\$][\w\.\-\$]*)(?:,(.*))?", st)
                    if not m:
                        raise ValueError(f"bad aperture definition {st}")
                    params = [float(v) for v in m.group(3).split("X")] if m.group(3) else []
                    ap = _Aperture(int(m.group(1)), m.group(2), params, macros, scale)
                    aps[ap.code] = ap
                    info["apertures"][ap.code] = ap.desc
                elif st.startswith("LP"):
                    dark = st[2] == "D"
                elif st.startswith("TF"):
                    f = st[2:].split(",")
                    info["file_attrs"][f[0]] = f[1:]
                elif st.startswith("TA"):
                    pass
                elif st.startswith("TO"):
                    f = st[2:].split(",")
                    oattr[f[0]] = tuple(f[1:])
                elif st.startswith("TD"):
                    name = st[2:]
                    if name:
                        oattr.pop(name, None)
                    else:
                        oattr = {}
                elif st.startswith(("IN", "LN")):
                    pass
                elif st in ("IPPOS", "OFA0B0", "MIA0B0", "SFA1B1", "SFA1.0B1.0", "IR0", "ASAXBY"):
                    pass
                elif st.startswith(("IP", "OF", "MI", "SF", "IR", "AS", "SR", "AB", "LM", "LR", "LS")):
                    if st in ("LMN", "LR0", "LR0.0", "LS1", "LS1.0", "SR", "SRX1Y1I0J0"):
                        continue
                    raise ValueError(f"image-altering statement not supported: {st}")
                else:
                    raise ValueError(f"unknown extended statement {st}")
            continue

        st = blk
        if st.startswith("G04"):
            continue
        if st in ("M02", "M00", "M01"):
            break
        # strip leading G codes that can prefix a data block
        while True:
            m = re.match(r"G(\d+)", st)
            if not m:
                break
            g = int(m.group(1))
            st = st[m.end():]
            if g in (1, 2, 3):
                interp = g
            elif g == 36:
                in_region = True
                contour, contours = [], []
            elif g == 37:
                flush_contour()
                for c in contours:
                    poly = clean(Polygon(c))
                    if not poly.is_empty:
                        objs.append(Obj("region", dark, poly, dict(oattr), "region"))
                in_region = False
                contour, contours = [], []
            elif g == 74:
                quadrant_multi = False
            elif g == 75:
                quadrant_multi = True
            elif g in (54, 55, 70, 71, 90, 91):
                if g == 91:
                    raise ValueError("incremental coordinates not supported")
                if g == 70 and scale is None:
                    scale = IN
                if g == 71 and scale is None:
                    scale = 1.0
            else:
                raise ValueError(f"unsupported G code G{g}")
        if not st:
            continue
        m = re.fullmatch(r"D(\d+)", st)
        if m and int(m.group(1)) >= 10:
            cur_ap = aps[int(m.group(1))]
            continue
        m = re.fullmatch(r"(?:X([+-]?\d+))?(?:Y([+-]?\d+))?(?:I([+-]?\d+))?(?:J([+-]?\d+))?(?:D0?([123]))?", st)
        if not m:
            raise ValueError(f"unparsed data block {st!r} in {path}")
        nx = conv(m.group(1)) if m.group(1) is not None else x
        ny = conv(m.group(2)) if m.group(2) is not None else y
        io = conv(m.group(3)) if m.group(3) is not None else 0.0
        jo = conv(m.group(4)) if m.group(4) is not None else 0.0
        op = int(m.group(5)) if m.group(5) else 1  # deprecated modal D01 assumed
        if m.group(5) is None and m.group(1) is None and m.group(2) is None:
            continue
        if op == 2:
            if in_region:
                flush_contour()
                contour = [(nx, ny)]
        elif op == 1:
            if interp == 1:
                pts = [(x, y), (nx, ny)]
            else:
                if not quadrant_multi:
                    raise ValueError("single-quadrant arcs (G74) not supported")
                pts = arc_points(x, y, nx, ny, x + io, y + jo, interp == 2)
            if in_region:
                if not contour:
                    contour = [(x, y)]
                contour.extend(pts[1:])
            else:
                if cur_ap is None:
                    raise ValueError("draw without aperture")
                if cur_ap.diameter is not None:
                    if len(pts) == 2 and pts[0] == pts[1]:
                        g = circle(nx, ny, cur_ap.diameter)
                    else:
                        g = LineString(pts).buffer(cur_ap.diameter / 2.0, quad_segs=QS)
                elif interp == 1 and cur_ap.template == "R":
                    a = affinity.translate(cur_ap.geom, x, y)
                    b = affinity.translate(cur_ap.geom, nx, ny)
                    g = a.union(b).convex_hull
                else:
                    raise ValueError(f"draw with unsupported aperture {cur_ap.desc}")
                objs.append(Obj("draw" if interp == 1 else "arc", dark, g, dict(oattr), cur_ap.desc,
                                extra={"width": cur_ap.diameter, "pts": (pts[0], pts[-1])}))
        elif op == 3:
            if in_region:
                raise ValueError("flash inside region")
            g = affinity.translate(cur_ap.geom, nx, ny)
            objs.append(Obj("flash", dark, g, dict(oattr), cur_ap.desc, pos=(nx, ny)))
        x, y = nx, ny
    return objs, info


# --------------------------------------------------------------------------
# ODB++ features
# --------------------------------------------------------------------------
def _odb_std_symbol(name):
    """Standard ODB++ symbol name -> shapely geometry at origin (mm) or None."""
    num = r"([0-9]*\.?[0-9]+)"
    m = re.fullmatch(rf"r{num}", name)
    if m:
        return circle(0, 0, float(m.group(1)) * MIL)
    m = re.fullmatch(rf"s{num}", name)
    if m:
        s = float(m.group(1)) * MIL
        return rect(0, 0, s, s)
    m = re.fullmatch(rf"rect{num}x{num}", name)
    if m:
        return rect(0, 0, float(m.group(1)) * MIL, float(m.group(2)) * MIL)
    m = re.fullmatch(rf"rect{num}x{num}xr{num}", name)
    if m:
        return roundrect(0, 0, float(m.group(1)) * MIL, float(m.group(2)) * MIL, float(m.group(3)) * MIL)
    m = re.fullmatch(rf"oval{num}x{num}", name)
    if m:
        return obround(0, 0, float(m.group(1)) * MIL, float(m.group(2)) * MIL)
    m = re.fullmatch(rf"donut_r{num}x{num}", name)
    if m:
        return circle(0, 0, float(m.group(1)) * MIL).difference(circle(0, 0, float(m.group(2)) * MIL))
    return None


def _odb_orient(g, orient, angle=0.0):
    """ODB++ pad orientation: 0-3 = 0/90/180/270 clockwise; 4-7 same, mirrored in X first."""
    if orient in (8, 9):
        if orient == 9:
            g = affinity.scale(g, xfact=-1, yfact=1, origin=(0, 0))
        return affinity.rotate(g, -angle, origin=(0, 0))
    if orient >= 4:
        g = affinity.scale(g, xfact=-1, yfact=1, origin=(0, 0))
        orient -= 4
    if orient:
        g = affinity.rotate(g, -90.0 * orient, origin=(0, 0))
    return g


def read_odb(job_dir, step=None, layer=None, features_path=None, _depth=0):
    """Parse an ODB++ features file -> list[Obj] in mm (file coordinates)."""
    path = features_path or os.path.join(job_dir, "steps", step, "layers", layer, "features")
    syms, attr_names, attr_texts = {}, {}, {}
    objs = []
    unit = IN
    sym_cache = {}

    def sym_geom(idx):
        name = syms[idx]
        if name not in sym_cache:
            g = _odb_std_symbol(name)
            if g is None:
                sp = os.path.join(job_dir, "symbols", name, "features")
                if not os.path.exists(sp):
                    raise ValueError(f"unknown symbol {name}")
                if _depth > 3:
                    raise ValueError("symbol recursion too deep")
                g = paint(read_odb(job_dir, features_path=sp, _depth=_depth + 1))
            sym_cache[name] = g
        return sym_cache[name]

    def sym_round_d(idx):
        m = re.fullmatch(r"r([0-9]*\.?[0-9]+)", syms[idx])
        return float(m.group(1)) * MIL if m else None

    def parse_attrs(s):
        out = {}
        if not s:
            return out
        for part in s.split(","):
            if not part:
                continue
            k, _, v = part.partition("=")
            out[attr_names.get(int(k), k)] = v if v != "" else True
        return out

    lines = open(path, "r", encoding="latin-1").read().splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i].strip()
        i += 1
        if not ln or ln.startswith("#"):
            continue
        if ln.startswith("U "):
            unit = {"INCH": IN, "MM": 1.0}[ln.split()[1]]
            continue
        if ln.startswith("UNITS="):
            unit = {"INCH": IN, "MM": 1.0}[ln.split("=")[1]]
            continue
        if ln.startswith("$"):
            k, name = ln[1:].split(None, 1)
            syms[int(k)] = name.split()[0]
            continue
        if ln.startswith("@"):
            k, name = ln[1:].split(None, 1)
            attr_names[int(k)] = name
            continue
        if ln.startswith("&"):
            k, name = ln[1:].split(None, 1)
            attr_texts[int(k)] = name
            continue
        body, _, attr_s = ln.partition(";")
        f = body.split()
        rec = f[0]
        attrs = parse_attrs(attr_s)
        if rec == "P":
            x, y = float(f[1]) * unit, float(f[2]) * unit
            idx = int(f[3])
            dark = f[4] == "P"
            orient = int(f[6])
            angle = float(f[7]) if orient in (8, 9) else 0.0
            g = _odb_orient(sym_geom(idx), orient, angle)
            objs.append(Obj("flash", dark, affinity.translate(g, x, y), attrs, syms[idx], pos=(x, y),
                            extra={"orient": orient}))
        elif rec == "L":
            xs, ys, xe, ye = (float(v) * unit for v in f[1:5])
            idx = int(f[5])
            dark = f[6] == "P"
            d = sym_round_d(idx)
            if d is not None:
                g = circle(xs, ys, d) if (xs, ys) == (xe, ye) else LineString([(xs, ys), (xe, ye)]).buffer(d / 2.0, quad_segs=QS)
            else:
                sg = sym_geom(idx)
                g = affinity.translate(sg, xs, ys).union(affinity.translate(sg, xe, ye)).convex_hull
            objs.append(Obj("draw", dark, g, attrs, syms[idx], extra={"width": d, "pts": ((xs, ys), (xe, ye))}))
        elif rec == "A":
            xs, ys, xe, ye, xc, yc = (float(v) * unit for v in f[1:7])
            idx = int(f[7])
            dark = f[8] == "P"
            cw = f[10] == "Y"
            d = sym_round_d(idx)
            if d is None:
                raise ValueError("arc with non-round symbol")
            pts = arc_points(xs, ys, xe, ye, xc, yc, cw)
            objs.append(Obj("arc", dark, LineString(pts).buffer(d / 2.0, quad_segs=QS), attrs, syms[idx],
                            extra={"width": d, "pts": ((xs, ys), (xe, ye)), "centre": (xc, yc)}))
        elif rec == "T":
            m = re.match(r"T\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+'(.*)'", body)
            x, y = float(m.group(1)) * unit, float(m.group(2)) * unit
            objs.append(Obj("text", m.group(4) == "P", None, attrs, m.group(3), pos=(x, y),
                            extra={"text": m.group(9), "orient": int(m.group(5))}))
        elif rec == "S":
            dark = f[1] == "P"
            islands, holes = [], []
            cur, cur_hole = None, False
            while i < len(lines):
                s = lines[i].strip()
                i += 1
                if not s:
                    continue
                g = s.split()
                if g[0] == "OB":
                    cur = [(float(g[1]) * unit, float(g[2]) * unit)]
                    cur_hole = g[3] == "H"
                elif g[0] == "OS":
                    cur.append((float(g[1]) * unit, float(g[2]) * unit))
                elif g[0] == "OC":
                    xe, ye, xc, yc = (float(v) * unit for v in g[1:5])
                    pts = arc_points(cur[-1][0], cur[-1][1], xe, ye, xc, yc, g[5] == "Y")
                    cur.extend(pts[1:])
                elif g[0] == "OE":
                    (holes if cur_hole else islands).append(cur)
                    cur = None
                elif g[0] == "SE":
                    break
                else:
                    raise ValueError(f"unexpected surface record {s}")
            isl = unary_union([clean(Polygon(p)) for p in islands if len(p) >= 3]) if islands else Polygon()
            if holes:
                isl = isl.difference(unary_union([clean(Polygon(p)) for p in holes if len(p) >= 3]))
            objs.append(Obj("region", dark, clean(isl), attrs, "surface",
                            extra={"islands": len(islands), "holes": len(holes)}))
        else:
            raise ValueError(f"unsupported ODB++ record {ln!r} in {path}")
    return objs


def read_odb_tools(job_dir, step, layer):
    """Parse an ODB++ drill/rout `tools` file -> list of dicts (sizes in mm)."""
    path = os.path.join(job_dir, "steps", step, "layers", layer, "tools")
    tools, cur = [], None
    for ln in open(path, encoding="latin-1"):
        ln = ln.strip()
        if ln.startswith("TOOLS {"):
            cur = {}
        elif ln == "}" and cur is not None:
            tools.append(cur)
            cur = None
        elif cur is not None and "=" in ln:
            k, v = ln.split("=", 1)
            cur[k] = v
    for t in tools:
        for k in ("FINISH_SIZE", "DRILL_SIZE", "SLOT_LENGTH"):
            t[k + "_MM"] = round(float(t[k]) * MIL, 6)
    return tools


# --------------------------------------------------------------------------
# Excellon (KiCad flavour)
# --------------------------------------------------------------------------
def read_excellon(path):
    tools, objs = {}, []
    scale = 1.0
    cur = None
    plated = None
    header = True
    for ln in open(path, encoding="latin-1"):
        ln = ln.strip()
        if not ln:
            continue
        if ln.startswith(";"):
            if "TF.FileFunction" in ln:
                plated = "NonPlated" not in ln
            continue
        if header:
            if ln == "METRIC" or ln.startswith("METRIC"):
                scale = 1.0
            elif ln.startswith("INCH"):
                scale = IN
            m = re.fullmatch(r"T(\d+)C([\d\.]+)", ln)
            if m:
                tools[int(m.group(1))] = float(m.group(2)) * scale
            if ln == "%":
                header = False
            continue
        m = re.fullmatch(r"T(\d+)", ln)
        if m:
            cur = int(m.group(1))
            continue
        m = re.fullmatch(r"X([\-\d\.]+)Y([\-\d\.]+)G85X([\-\d\.]+)Y([\-\d\.]+)", ln)
        if m:
            x1, y1, x2, y2 = (float(v) * scale for v in m.groups())
            d = tools[cur]
            objs.append(Obj("slot", True, LineString([(x1, y1), (x2, y2)]).buffer(d / 2.0, quad_segs=QS),
                            {"plated": plated}, f"T{cur} d{d:g}", pos=((x1 + x2) / 2, (y1 + y2) / 2),
                            extra={"d": d, "pts": ((x1, y1), (x2, y2))}))
            continue
        m = re.fullmatch(r"X([\-\d\.]+)Y([\-\d\.]+)", ln)
        if m:
            x, y = float(m.group(1)) * scale, float(m.group(2)) * scale
            d = tools[cur]
            objs.append(Obj("drill", True, circle(x, y, d), {"plated": plated}, f"T{cur} d{d:g}", pos=(x, y),
                            extra={"d": d}))
            continue
        if ln in ("G90", "G05", "M30", "M48", "FMAT,2") or ln.startswith(("G00", "M15", "M16")):
            continue
        raise ValueError(f"unsupported Excellon line {ln!r}")
    return objs


# --------------------------------------------------------------------------
# frames
# --------------------------------------------------------------------------
BOARD_W, BOARD_H = 30.0, 34.0
PANEL_DX, PANEL_DY = 20.0, 18.0   # verified from ODB++ set step-repeat and CAM outline


def kicad_to_unit(g):
    """KiCad Gerber/Excellon frame (X right, Y = -y_down) -> unit frame U (origin bottom-left, Y up)."""
    return affinity.translate(g, 0.0, BOARD_H)


def panel_to_unit(g):
    """JLC panel frame (mm) -> unit frame U."""
    return affinity.translate(g, -PANEL_DX, -PANEL_DY)


def unit_xy_to_top(x, y):
    """Unit frame U point -> top-view board coordinates (X right, Y down) used by the brief."""
    return (x, BOARD_H - y)


def top_to_unit_xy(x, y):
    return (x, BOARD_H - y)
