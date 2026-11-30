"""How much 'Bridge' / 'Overhang wall' extrusion in a sliced plate prints over air.

usage: python3 check_overhang_air.py PLATE.gcode.3mf OUT.json
Each layer's extrusion is rasterised on a 0.1 mm grid. A bridge/overhang point of the next layer counts as
'over air' when nothing below holds it up: no wall/skin extrusion of the layer below within 0.46 mm (half a
0.42 mm line plus 0.25 mm) and no sparse infill of the layer below within 3.2 mm (just over half the 6 mm gap
of a 15 % grid, so bridging the first skin over sparse infill, which is normal, is not counted as air). Reports totals per feature and clusters of over-air
extrusion (location, height, length). NumPy + SciPy, streams the G-code.
"""
import sys, re, json, zipfile, collections
import numpy as np
from scipy.ndimage import binary_dilation
src, dest = sys.argv[1], sys.argv[2]
g = zipfile.ZipFile(src).read('Metadata/plate_1.gcode').decode()
CELL = 0.1; N = int(260 / CELL); R = 5; RI = 32
yy, xx = np.mgrid[-R:R + 1, -R:R + 1]; DISK = (xx ** 2 + yy ** 2) <= R * R
yi, xi = np.mgrid[-RI:RI + 1, -RI:RI + 1]; DISKI = (xi ** 2 + yi ** 2) <= RI * RI
num = re.compile(r'([XYE])(-?\d*\.?\d+)')
def layer_paths(L):
    feat = None; x = y = None; out = []
    for line in L.splitlines():
        if line.startswith('; FEATURE:'): feat = line[10:].strip(); continue
        if not line.startswith(('G1', 'G0')): continue
        d = dict((k, float(v)) for k, v in num.findall(line.split(';')[0]))
        nx, ny = d.get('X', x), d.get('Y', y)
        if line.startswith('G1') and d.get('E', 0) > 0 and x is not None: out.append((feat, x, y, nx, ny))
        x, y = nx, ny
    return out
def sample(paths, step=0.1):
    pts = []
    for _, x0, y0, x1, y1 in paths:
        n = max(1, int(np.hypot(x1 - x0, y1 - y0) / step)); t = np.linspace(0, 1, n + 1)
        pts.append(np.c_[x0 + t * (x1 - x0), y0 + t * (y1 - y0)])
    return np.concatenate(pts) if pts else np.zeros((0, 2))
tot = collections.Counter(); air = []; prev = None; z = 0.0
for L in g.split('; CHANGE_LAYER')[1:]:
    m = re.search(r'; Z_HEIGHT: ([\d.]+)', L); z = float(m.group(1)) if m else z
    paths = layer_paths(L)
    if not paths: continue
    chk = [p for p in paths if p[0] in ('Bridge', 'Internal Bridge', 'Overhang wall')]
    if prev is not None and chk:
        for f, x0, y0, x1, y1 in chk:
            l = float(np.hypot(x1 - x0, y1 - y0)); n = max(1, int(l / 0.5)); t = (np.arange(n) + 0.5) / n
            px, py = x0 + t * (x1 - x0), y0 + t * (y1 - y0)
            ok = prev[np.clip((py / CELL).astype(int), 0, N - 1), np.clip((px / CELL).astype(int), 0, N - 1)]
            tot[(f, 'supported')] += l * ok.mean(); tot[(f, 'over_air')] += l * (1 - ok.mean())
            for a, b, o in zip(px, py, ok):
                if not o: air.append((a, b, z, l / n, f))
    def mark(pp, rad, disk):
        grid = np.zeros((N, N), bool)
        if not pp: return grid
        s = sample(pp); grid[np.clip((s[:, 1] / CELL).astype(int), 0, N - 1), np.clip((s[:, 0] / CELL).astype(int), 0, N - 1)] = True
        r0, r1 = np.where(grid.any(1))[0][[0, -1]]; c0, c1 = np.where(grid.any(0))[0][[0, -1]]
        sl = (slice(max(r0 - rad, 0), r1 + rad + 1), slice(max(c0 - rad, 0), c1 + rad + 1))
        grid[sl] = binary_dilation(grid[sl], structure=disk); return grid
    prev = mark([p for p in paths if p[0] != 'Sparse infill'], R, DISK) | mark([p for p in paths if p[0] == 'Sparse infill'], RI, DISKI)
clusters = []
for px, py, pz, l, f in air:
    for c in clusters:
        if abs(c['z'] - pz) <= 0.41 and np.hypot(c['x'] - px, c['y'] - py) < 6: c['len_mm'] += l; break
    else: clusters.append({'x': px, 'y': py, 'z': pz, 'len_mm': l, 'feature': f})
res = {'file': src, 'method': __doc__.strip().splitlines()[3:6], 'totals_mm': {'%s %s' % k: round(v, 1) for k, v in sorted(tot.items())},
       'over_air_clusters': sorted([dict(c, x=round(c['x'], 1), y=round(c['y'], 1), z=round(c['z'], 2), len_mm=round(c['len_mm'], 1)) for c in clusters], key=lambda c: -c['len_mm'])}
json.dump(res, open(dest, 'w'), indent=1)
print(json.dumps(res['totals_mm'])); print('over-air clusters:', len(clusters)); [print('  ', c) for c in res['over_air_clusters'][:8]]
