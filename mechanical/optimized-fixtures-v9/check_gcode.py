"""Toolpath review of a sliced plate (.gcode.3mf from the bambu-printer skill's slice.sh).

usage: python3 check_gcode.py PLATE.gcode.3mf STL_STEM PLATE_CENTRE_X PLATE_CENTRE_Y OUT.json

- Census of every 'Overhang wall', 'Bridge' and 'Internal Bridge' extrusion,
  clustered in 3D and labelled with the design feature it belongs to
  (station tower, controller relief, rod boss, frame member), in assembly
  coordinates, so each one can be judged against the CAD.
- At every M2 pilot (16): no overhang/bridge/sparse infill within the seat
  column over the threaded length, and the hole diameter recovered from the
  innermost wall path (path diameter - 0.42 mm line width).
- Wall-loop evidence: wall-path crossings of a probe line across a tower foot
  (expects 2 x 5 with the tower modifier) and across a frame member (2 x 3).
Pure Python + NumPy; reads the G-code as a stream.
"""
import sys, json, math, re, zipfile, io, collections
import numpy as np
from fixture_config import ROOT, OUT, P, G
import frame_layout as FL

src, stem, cx, cy, dest = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), sys.argv[5]
A = json.loads((OUT/'validation.json').read_text())['parts'][stem]
off = np.array(A['print_offset_mm']); size = np.array(A['bounds_mm'])
# assembly -> bed: + print offset, - STL bbox centre (XY), + plate centre
shift = off + np.array([cx-size[0]/2, cy-size[1]/2, 0.0])
def to_bed(p): return np.asarray(p, float)+shift[:len(p)]
def to_asm(p): return np.asarray(p, float)-shift[:len(p)]
WATCH = {'Overhang wall', 'Bridge', 'Internal Bridge'}
WALLS = {'Outer wall', 'Inner wall', 'Overhang wall'}
Z = P['frame_bottom_z_mm']
# pilots, in bed coordinates, with their threaded z range (bed z)
pilots = []
for i, q in enumerate(G['positions_mm']):
    for k in ('H3', 'H4'):
        x, y = FL.post(i, k); tip = q[2]-P['m2_screw_length_mm']
        pilots.append({'station': i+1, 'post': k, 'bed_xy': to_bed([x, y]).tolist(), 'thread_bed_z': [tip-Z, q[2]-1.6-Z]})
pil_xy = np.array([p['bed_xy'] for p in pilots]) if pilots else np.zeros((0, 2))
col_r = P['m2_seat_column_diameter_mm']/2

watch = []                      # (z, feat, x0, y0, x1, y1)
near = collections.defaultdict(lambda: collections.defaultdict(float))   # pilot -> feature -> mm (thread zone)
inner_pts = collections.defaultdict(list)                                # pilot -> [(r) of innermost wall points]
layers = {}                     # z -> list of wall segments (only for probe layers)
probe_z = None
x = y = z = 0.0; feat = None; total = collections.defaultdict(float); bounds = [1e9, 1e9, -1e9, -1e9]
gz = zipfile.ZipFile(src).read('Metadata/plate_1.gcode').decode()
cfg = {}
s = gz.index('; CONFIG_BLOCK_START'); e = gz.index('; CONFIG_BLOCK_END')
for l in gz[s:e].splitlines()[1:]:
    if ' = ' in l: k, v = l[2:].split(' = ', 1); cfg[k] = v
segs_by_layer = collections.defaultdict(list)
for line in io.StringIO(gz):
    if line.startswith('; FEATURE:'): feat = line.split(':', 1)[1].strip(); continue
    if line.startswith('; Z_HEIGHT:'): z = float(line.split(':')[1]); continue
    if not line.startswith('G1'): continue
    c = line.split(';', 1)[0].split()
    nx, ny, ne = x, y, 0.0
    for w in c[1:]:
        if w[0] == 'X': nx = float(w[1:])
        elif w[0] == 'Y': ny = float(w[1:])
        elif w[0] == 'E': ne = float(w[1:])
    if ne > 0 and (nx != x or ny != y) and feat:
        L = math.hypot(nx-x, ny-y); total[feat] += L
        bounds = [min(bounds[0], x, nx), min(bounds[1], y, ny), max(bounds[2], x, nx), max(bounds[3], y, ny)]
        if feat in WATCH: watch.append((z, feat, x, y, nx, ny))
        if len(pil_xy):
            mx, my = (x+nx)/2, (y+ny)/2; d = np.hypot(pil_xy[:, 0]-mx, pil_xy[:, 1]-my); k = int(np.argmin(d))
            if d[k] <= col_r:
                tz = pilots[k]['thread_bed_z']
                if tz[0] <= z <= tz[1]:
                    near[k][feat] += L
                    if feat in ('Outer wall', 'Inner wall') and d[k] < 1.6:
                        inner_pts[k] += [math.hypot(x-pil_xy[k, 0], y-pil_xy[k, 1]), math.hypot(nx-pil_xy[k, 0], ny-pil_xy[k, 1])]
        if feat in WALLS: segs_by_layer[round(z, 2)].append((x, y, nx, ny))
    x, y = nx, ny
# ---- cluster the watched extrusions (2 mm cells, adjacent layers)
cells = collections.defaultdict(list)
for idx, (zz, f, x0, y0, x1, y1) in enumerate(watch): cells[(int((x0+x1)/4), int((y0+y1)/4), int(round(zz/0.2)))].append(idx)
parent = {c: c for c in cells}
def find(c):
    while parent[c] != c: parent[c] = parent[parent[c]]; c = parent[c]
    return c
for c in cells:
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                o = (c[0]+dx, c[1]+dy, c[2]+dz)
                if o in cells: parent[find(o)] = find(c)
groups = collections.defaultdict(list)
for c, ids in cells.items(): groups[find(c)] += ids
# ---- label each cluster with the design feature it sits on (assembly coordinates)
cxs, cys, czb = G['controller_bottom_face_xyz_mm']
reliefs = [(cxs+dx, cys+dy) for dx, dy in FL.H['controller']['mounting_holes_xy'].values()]   # real E7 holes (2026-12-01)
def local_of(i, px, py):
    q = G['positions_mm'][i]; b = math.radians(G['module_yaw_deg'][i]); co, si = math.cos(b), math.sin(b)
    dx, dy = px-q[0], py-q[1]; ox, oy = FL.SEAT_ORIGIN
    return ox+co*dx+si*dy, oy+si*dx-co*dy
def label(ax, ay, az):
    for i, q in enumerate(G['positions_mm']):
        lx, ly = local_of(i, ax, ay)
        if -3 <= lx <= 33 and 18 <= ly <= 38:
            lz = az-q[2]
            if min(math.dist((lx, ly), (xx, 30)) for xx in (4, 26)) <= col_r and lz > -12.5: what = 'M2 seat column / pilot'
            elif ly >= 33.5 and -6.4 <= lz <= -4.5: what = 'rear edge-stop arm (2.4 mm overhang, as v8)'
            elif lx <= 1.2 and -6.4 <= lz <= -4.5: what = 'side edge-stop arm (2.4 mm overhang, as v8)'
            elif 28 <= ly <= 32.2 and -8.4 <= lz <= -7.6: what = 'rear bar bridge between posts (16 mm, as v8)'
            elif 30 <= ly <= 33.5 and lz < -7.6: what = 'X-brace (as v8)'
            else: what = 'tower other'
            return 'station %d: %s' % (i+1, what)
    for rx, ry in reliefs:
        if math.dist((ax, ay), (rx, ry)) <= 3.2: return 'controller-screw relief cone (45 deg)'
    for rx, ry in FL.rods():
        if math.dist((ax, ay), (rx, ry)) <= P['rod_boss_radius_mm']+.5: return 'rod boss'
    return 'frame member'
clusters = []
for ids in groups.values():
    pts = np.array([[(watch[i][2]+watch[i][4])/2, (watch[i][3]+watch[i][5])/2, watch[i][0]] for i in ids])
    feats = collections.Counter(); length = 0.0
    for i in ids:
        L = math.hypot(watch[i][4]-watch[i][2], watch[i][5]-watch[i][3]); feats[watch[i][1]] += L; length += L
    c = pts.mean(0); asm = to_asm(c)
    clusters.append({'label': label(*asm), 'bed_xyz_centre': [round(v, 2) for v in c], 'assembly_xyz_centre': [round(v, 2) for v in asm],
                     'bed_z_range': [round(pts[:, 2].min(), 2), round(pts[:, 2].max(), 2)],
                     'xy_extent_mm': [round(float(np.ptp(pts[:, 0])), 2), round(float(np.ptp(pts[:, 1])), 2)],
                     'mm_by_feature': {k: round(v, 1) for k, v in feats.items()}, 'mm': round(length, 1)})
clusters.sort(key=lambda c: (c['label'], c['bed_z_range'][0]))
summary = collections.defaultdict(lambda: collections.defaultdict(float))
for c in clusters:
    key = c['label'].split(': ', 1)[-1]
    for f, v in c['mm_by_feature'].items(): summary[key][f] += v
# ---- pilots
pil = []
for k, p in enumerate(pilots):
    rs = np.array(inner_pts[k]); r_path = float(np.median(rs)) if len(rs) else None
    bad = {f: round(v, 1) for f, v in near[k].items() if f in WATCH or f == 'Sparse infill'}
    pil.append(dict(p, features_within_column_mm={f: round(v, 1) for f, v in near[k].items()}, forbidden_mm=bad,
                    hole_diameter_from_path_mm=None if r_path is None else round(2*r_path-0.42, 3)))
# ---- wall-loop evidence: crossings of probe lines
def crossings(zl, a, b):
    segs = segs_by_layer.get(round(zl, 2), []); n = 0
    (ax, ay), (bx, by) = a, b
    for x0, y0, x1, y1 in segs:
        d1 = (bx-ax)*(y0-ay)-(by-ay)*(x0-ax); d2 = (bx-ax)*(y1-ay)-(by-ay)*(x1-ax)
        d3 = (x1-x0)*(ay-y0)-(y1-y0)*(ax-x0); d4 = (x1-x0)*(by-y0)-(y1-y0)*(bx-x0)
        if d1*d2 < 0 and d3*d4 < 0: n += 1
    return n
probes = {}
if stem == 'array-frame-one-piece':
    zl = 6.0  # bed z, inside tower feet and frame members
    for i in range(8):
        b = math.radians(G['module_yaw_deg'][i])
        def bxy(lx, ly):
            return to_bed(FL.board_xy(i, lx, ly)).tolist()
        probes['station %d tower foot across (local x=15)' % (i+1)] = crossings(zl, bxy(15, 25.0), bxy(15, 35.0))
    for name, a, bb in FL.segments():
        if name in ('left_rail', 'right_rail'):
            mid = ((a[0]+bb[0])/2, -40.0)
            probes[name+' across at y=-40'] = crossings(zl, to_bed([mid[0]-6, mid[1]]).tolist(), to_bed([mid[0]+6, mid[1]]).tolist())
report = {'file': src, 'object': stem, 'plate_centre_xy': [cx, cy], 'extrusion_bounds_bed_xy': [round(v, 2) for v in bounds],
          'expected_part_bounds_bed_xy': [round(v, 2) for v in [cx-size[0]/2, cy-size[1]/2, cx+size[0]/2, cy+size[1]/2]],
          'extrusion_mm_by_feature': {k: round(v, 1) for k, v in sorted(total.items())},
          'watched_mm_by_design_feature': {k: {f: round(v, 1) for f, v in d.items()} for k, d in sorted(summary.items())},
          'clusters': clusters, 'pilots': pil, 'wall_probe_crossings': probes,
          'config': {k: cfg.get(k) for k in ('wall_loops', 'sparse_infill_density', 'filament_settings_id', 'print_settings_id', 'curr_bed_type', 'nozzle_temperature', 'hot_plate_temp', 'textured_plate_temp', 'detect_overhang_wall', 'elefant_foot_compensation')}}
json.dump(report, open(dest, 'w'), indent=1)
print('extrusion bounds', report['extrusion_bounds_bed_xy'], 'expected part', report['expected_part_bounds_bed_xy'])
print('watched (overhang/bridge) mm by design feature:')
for k, d in report['watched_mm_by_design_feature'].items(): print('  ', k, d)
print('pilots with forbidden features:', [(p['station'], p['post'], p['forbidden_mm']) for p in pil if p['forbidden_mm']])
print('pilot hole dia from paths:', sorted({p['hole_diameter_from_path_mm'] for p in pil if p['hole_diameter_from_path_mm'] is not None}))
print('probe crossings:', probes)
