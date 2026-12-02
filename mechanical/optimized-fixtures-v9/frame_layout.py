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
import json, math
from fixture_config import ROOT, P, G

H = json.loads((ROOT/P['hardware_file']).read_text())
# Seat frame ("board-local" below): the mic board seen from above, from its acoustic face, x along
# the board's 30 mm side, y along its 34 mm side (the RJ45 mouth at y 0, the towers at y 21-35.5),
# z depth below the acoustic face. The towers, seats, pilots and stops are built in this frame.
# The real D2 board sits component side down, so KiCad (kx, ky), which is seen from the component
# side, is at seat-frame (30 - kx, ky). Until 2026-12-01 the CAD put KiCad coordinates straight
# into this frame, which mirrored every board (see README, "Handedness fix").
BOARD_W = H['module']['pcb_local_xy_bounds'][0][1]


def seat(kx, ky):
    """KiCad (component-side view) point of the D2 board -> seat frame of the real board."""
    return (BOARD_W - kx, ky)


def seat_x_bounds(x0, x1):
    """KiCad x interval -> seat-frame x interval (mirrored, so the ends swap)."""
    return (BOARD_W - x1, BOARD_W - x0)


# Real acoustic port (MK1's 0.8 mm NPTH at KiCad 14.68, 23) in the seat frame: (15.32, 23).
REAL_PORT = seat(*H['module']['acoustic_port_local_xy'])
# Seat-frame point placed on the assessed coordinate. For the build this is the real port, so the
# real ports land exactly on the assessed positions. Cole's printed frame (da116f5) used (14.68, 23),
# the mirrored port, so its real ports sit 0.64 mm off in seat-frame x (as_built_*).
SEAT_ORIGIN = tuple(P['module_seat_frame_port_xy_mm'])
AS_BUILT_ORIGIN = tuple(P['as_built_seat_frame_origin_xy_mm'])

POST_LOCAL = {'H1': (4.0, 25.0), 'H3': (4.0, 30.0), 'H4': (26.0, 30.0)}
# Tower post names (frame_paths tokens "S4H3" etc.) keep the old CAD hole names. On the real board
# the H1 post (4, 25) carries the H2 slot, the H3 post (4, 30) the H4 hole and the H4 post (26, 30) H3.
POST_REAL_HOLE = {'H1': 'H2 (slot)', 'H3': 'H4', 'H4': 'H3'}


def board_xy(i, x, y, origin=None):
    """Seat-frame (x, y) of station i (0-based) -> global plan (x, y)."""
    ox, oy = origin or SEAT_ORIGIN
    q = G['positions_mm'][i]; b = math.radians(G['module_yaw_deg'][i]); co, si = math.cos(b), math.sin(b)
    return (q[0] + co*(x-ox) + si*(y-oy), q[1] + si*(x-ox) - co*(y-oy))


def board_xyz(i, x, y, depth, origin=None):
    """Seat-frame point at `depth` below the acoustic face -> global (x, y, z)."""
    return (*board_xy(i, x, y, origin), G['positions_mm'][i][2]-depth)


def jack_bounds_local():
    """Seat-frame ((x0, x1), (y0, y1)) of the real D2 RJ45 courtyard (J1)."""
    S = json.loads((ROOT/P['component_courtyards_file']).read_text())
    (x0, x1), (y0, y1) = next(c['bounds_xy_mm'] for c in S['components'] if c['reference'] == 'J1')
    return seat_x_bounds(x0, x1), (y0, y1)


def station_ports():
    """Controller port label plugged into each station (1..8), from parameters.json."""
    return list(P['station_controller_ports'])


def connector_endpoints(origin=None):
    """Cable end geometry per station: controller mouth and 20 mm departure, module mouth and departure.

    Controller mouths and directions are the real E7 board's (hardware_constraints.json, real labels).
    The module mouth is the real D2 jack's (KiCad rj45_mouth_local_xy, mirrored into the seat frame),
    7 mm below the acoustic face; its departure is seat-frame -y (out of the board's front edge).
    """
    C = H['controller']; M = H['module']; cx, cy, cz = G['controller_bottom_face_xyz_mm']
    dep_c = H['cables']['controller_straight_departure']; dep_m = H['cables']['module_straight_departure']
    mx, my = seat(*M['rj45_mouth_local_xy']); out = []
    for i, port in enumerate(station_ports()):
        px, py = C['port_mouths_xy'][port]; dx, dy = C['port_departure_directions_xy'][port]
        a = [cx+px, cy+py, cz-C['mouth_z_below_bottom_face']]; b = [a[0]+dep_c*dx, a[1]+dep_c*dy, a[2]]
        m = list(board_xyz(i, mx, my, M['mouth_z_below_bottom_face'], origin))
        e = list(board_xyz(i, mx, my-dep_m, M['mouth_z_below_bottom_face'], origin))
        out.append({'station': i+1, 'controller_port': port, 'controller_mouth_xyz_mm': a, 'controller_departure_end_xyz_mm': b,
                    'module_mouth_xyz_mm': m, 'module_departure_end_xyz_mm': e})
    return out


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
    """Plan polygon of tower i's footprint (tower_footprint_local_xy_mm, seat frame)."""
    (x0, y0), (x1, y1) = P['tower_footprint_local_xy_mm']
    return [board_xy(i, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]


def rods():
    OX, END = P['brace_outer_x_mm'], P['crossbar_y_mm']
    return [(-OX, -END), (OX, -END), (0.0, END)]
