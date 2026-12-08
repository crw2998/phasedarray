#!/usr/bin/env python3
"""Independent STL topology/volume readback; does not prove mechanical fit."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--case-dir', type=Path, default=ROOT.parents[1] / 'enclosure-A4')
args = parser.parse_args()
results = []
for name in ['back-shell', 'front-cover', 'rear-cap']:
    path = args.case_dir / 'output' / (name + '.stl')
    data = path.read_bytes()
    count = struct.unpack_from('<I', data, 80)[0]
    assert len(data) == 84 + 50 * count, f'Expected binary STL: {path}'
    edges, winding = Counter(), Counter()
    volume = 0.0
    lows, highs = [float('inf')] * 3, [float('-inf')] * 3
    zero_area = 0
    for i in range(count):
        values = struct.unpack_from('<12fH', data, 84 + 50 * i)
        a, b, c = [tuple(values[k:k+3]) for k in [3, 6, 9]]
        for v in [a, b, c]:
            for j in range(3):
                lows[j], highs[j] = min(lows[j], v[j]), max(highs[j], v[j])
        u, v = [b[j]-a[j] for j in range(3)], [c[j]-a[j] for j in range(3)]
        cross = (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0])
        zero_area += sum(t*t for t in cross) < 1e-18
        volume += sum(a[j] * cross[j] for j in range(3)) / 6
        points = [tuple(round(t / 1e-5) for t in p) for p in [a, b, c]]
        for start, end in zip(points, points[1:] + points[:1]):
            key = tuple(sorted([start, end]))
            edges[key] += 1
            winding[key] += 1 if start < end else -1
    nonmanifold = sum(n != 2 for n in edges.values())
    inconsistent = sum(n != 0 for n in winding.values())
    results.append(dict(part=name, sha256=hashlib.sha256(data).hexdigest(), triangles=count,
                        bounds_mm=[lows, highs], volume_mm3=volume, zero_area_triangles=zero_area,
                        nonmanifold_edges=nonmanifold, inconsistent_edge_winding=inconsistent,
                        passed=not (nonmanifold or inconsistent or zero_area) and volume > 0))
report = dict(passed=all(r['passed'] for r in results), parts=results,
              scope='Binary STL readback, closed two-manifold edges, consistent winding, positive volume. Mechanical fit and self-intersections are separate checks.')
(ROOT / 'review/parent-case-mesh-check.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
if not report['passed']:
    raise SystemExit(1)
