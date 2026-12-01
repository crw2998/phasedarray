"""v9 one-piece frame layout in plan, shared by the CAD builder and the stiffness study.

Pure Python (no FreeCAD). Paths in parameters.json are lists of tokens:
  [x, y]                  a fixed point, mm
  "S4H3"                  station 4's H3 seat post (board hole H1/H3/H4)
  {"x": X, "y_of": "S7H3"} the point at x = X with the y of that post
Every member is a straight bar of frame_member_width_mm whose bottom is the
print bed. Posts that are not on a path get a short perpendicular stub to the
nearest path.

Tower feet: a tower listed in tower_feet_full_depth_stations has its foot top
at the member top (frame_member_depth_mm), so members run through its footprint
at full depth; the others keep v8's foot top (frame_thickness_mm +
tower_base_thickness_mm) and members are capped to it inside their footprint.
"""
import math
from fixture_config import P, G

POST_LOCAL = {'H1': (4.0, 25.0), 'H3': (4.0, 30.0), 'H4': (26.0, 30.0)}


def board_xy(i, x, y):
    """Board-local (x, y) of station i (0-based) -> global plan (x, y)."""
    q = G['positions_mm'][i]; b = math.radians(G['module_yaw_deg'][i]); co, si = math.cos(b), math.sin(b)
    return (q[0] + co*(x-14.68) + si*(y-23), q[1] + si*(x-14.68) - co*(y-23))


def post(i, k): return board_xy(i, *POST_LOCAL[k])


def resolve(tok):
    if isinstance(tok, str):
        return post(int(tok[1])-1, tok[2:])
    if isinstance(tok, dict):
        return (float(tok['x']), resolve(tok['y_of'])[1])
    return (float(tok[0]), float(tok[1]))


def paths():
    return {name: [resolve(t) for t in toks] for name, toks in P['frame_paths'].items()}


def segments():
    return [(name, a, b) for name, pts in paths().items() for a, b in zip(pts, pts[1:])]


def nearest_on_segment(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]; L2 = dx*dx+dy*dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0]-a[0])*dx+(p[1]-a[1])*dy)/L2))
    q = (a[0]+t*dx, a[1]+t*dy)
    return math.dist(p, q), q


def stubs():
    """(station, post, from_xy, to_xy) for every H3/H4 post not on a path."""
    segs = segments(); out = []
    for i in range(len(G['positions_mm'])):
        for k in ('H3', 'H4'):
            p = post(i, k)
            d, q = min((nearest_on_segment(p, a, b) for _, a, b in segs), key=lambda r: r[0])
            if d > P['frame_stub_min_offset_mm']: out.append((i, k, p, q))
    return out


def foot_top(i):
    """Global z of tower i's (0-based) foot top."""
    Z = P['frame_bottom_z_mm']
    if i+1 in P.get('tower_feet_full_depth_stations', []): return Z+P['frame_member_depth_mm']
    return Z+P['frame_thickness_mm']+P['tower_base_thickness_mm']


def footprint(i):
    """Plan polygon of tower i's footprint (tower_footprint_local_xy_mm, board-local)."""
    (x0, y0), (x1, y1) = P['tower_footprint_local_xy_mm']
    return [board_xy(i, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]


def rods():
    OX, END = P['brace_outer_x_mm'], P['crossbar_y_mm']
    return [(-OX, -END), (OX, -END), (0.0, END)]
