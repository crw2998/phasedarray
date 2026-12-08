#!/usr/bin/env python3
"""Simplify a COPY of routed copper, preserving pads, vias and branch junctions.

Each proposed straight/45-degree shortcut is accepted only if Rust clearance
checks remain clean. The caller must refill and run full independent DRC before
adopting the copy. This script does not overwrite the reviewed source board.
"""
import collections
import argparse
import json
import math
import subprocess
import sys
import uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "generator"))
from sexpr import A, parse, dump, child, children

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('board', type=Path)
parser.add_argument('--rounds', type=int, default=1)
parser.add_argument('--checks-per-chain', type=int, default=48)
args = parser.parse_args()
board = args.board.resolve()
exe = '/root/workspace/kicad-rs-target/debug/pcbr'


def run(*args):
    return json.loads(subprocess.check_output([exe, *args, '--board', str(board), '--json'], stderr=subprocess.PIPE))


def point(node, key):
    return tuple(round(float(v), 6) for v in child(node, key)[1:3])


def distance(p, a, z):
    dx, dy = z[0] - a[0], z[1] - a[1]
    den = dx * dx + dy * dy
    t = max(0, min(1, ((p[0]-a[0])*dx+(p[1]-a[1])*dy)/den)) if den else 0
    return math.hypot(p[0]-a[0]-t*dx, p[1]-a[1]-t*dy)


def length(points):
    return sum(math.dist(a, z) for a, z in zip(points, points[1:]))


def shortcuts(a, z):
    dx, dy = z[0]-a[0], z[1]-a[1]
    sx, sy = (1 if dx >= 0 else -1), (1 if dy >= 0 else -1)
    q = min(abs(dx), abs(dy))
    if abs(dx) < 1e-6 or abs(dy) < 1e-6 or abs(abs(dx)-abs(dy)) < 1e-6:
        yield [a, z]
    else:
        yield [a, (round(a[0]+sx*q, 6), round(a[1]+sy*q, 6)), z]
        yield [a, (round(z[0]-sx*q, 6), round(z[1]-sy*q, 6)), z]


assert run('conflicts')['count'] == 0, 'Start from a clearance-clean board'
scene = run('locate', '--region', '0,0,33,48', '--limit', '2000')
pads = [p for p in scene['items'] if p['kind'] == 'pad']
report = []

for round_index in range(args.rounds):
    b = parse(board.read_text())
    segments = children(b, 'segment')
    vias = [point(v, 'at') for v in children(b, 'via')]
    grouped = collections.defaultdict(list)
    for s in segments:
        if child(s, 'locked'):
            continue
        grouped[(child(s, 'net')[-1], child(s, 'layer')[1], child(s, 'width')[1])].append(s)
    changes = 0
    for (net, layer, width), ss in grouped.items():
        adjacency = collections.defaultdict(list)
        for i, s in enumerate(ss):
            adjacency[point(s, 'start')].append(i)
            adjacency[point(s, 'end')].append(i)
        protected = set(vias)
        for p in adjacency:
            for pad in pads:
                if pad['net'] != net or layer not in pad['layers']:
                    continue
                x, y = pad['at']; w, h = pad['size_mm']
                angle = math.radians(pad.get('rotation', 0))
                tx = (p[0]-x)*math.cos(angle)+(p[1]-y)*math.sin(angle)
                ty = -(p[0]-x)*math.sin(angle)+(p[1]-y)*math.cos(angle)
                if abs(tx) <= w/2+1e-5 and abs(ty) <= h/2+1e-5:
                    protected.add(p)
            # An endpoint may join the middle of another same-net track.
            for other in segments:
                if child(other, 'net')[-1] != net or child(other, 'layer')[1] != layer:
                    continue
                a, z = point(other, 'start'), point(other, 'end')
                if p not in (a, z) and distance(p, a, z) < 1e-5:
                    protected.update((p, a, z))
        used = set()
        chains = []
        for node, edges in adjacency.items():
            if len(edges) == 2 and node not in protected:
                continue
            for edge in edges:
                if edge in used:
                    continue
                pts, ids, cur, i = [node], [], node, edge
                while i not in used:
                    used.add(i); ids.append(i)
                    a, z = point(ss[i], 'start'), point(ss[i], 'end')
                    cur = z if a == cur else a; pts.append(cur)
                    if len(adjacency[cur]) != 2 or cur in protected:
                        break
                    i = next(q for q in adjacency[cur] if q != i)
                if len(ids) >= 3:
                    chains.append((pts, ids))
        for pts, ids in sorted(chains, key=lambda c: -len(c[1])):
            # Full-chain shortcuts first, then bounded subchains for corridors.
            windows = [(0, len(pts)-1)]
            windows += [(i, j) for j in range(len(pts)-1, 2, -1) for i in range(j-2)
                        if (i, j) != windows[0]]
            accepted = False
            checks = 0
            for lo, hi in windows:
                if accepted or checks >= args.checks_per_chain:
                    break
                old = pts[lo:hi+1]
                for proposed in shortcuts(old[0], old[-1]):
                    if len(proposed) >= len(old) or length(proposed) > length(old)+0.001:
                        continue
                    original = board.read_text(); current = parse(original)
                    removed = {child(ss[i], 'uuid')[1] for i in ids[lo:hi]}
                    current[:] = [v for v in current if not (isinstance(v, list) and v and v[0] == 'segment'
                                  and child(v, 'uuid')[1] in removed)]
                    for a, z in zip(proposed, proposed[1:]):
                        current.append([A('segment'), [A('start'), A(str(a[0])), A(str(a[1]))],
                                        [A('end'), A(str(z[0])), A(str(z[1]))], [A('width'), width],
                                        [A('layer'), layer], [A('net'), net], [A('uuid'), str(uuid.uuid4())]])
                    board.write_text(dump(current)+'\n')
                    check = run('conflicts', '--limit', '500')
                    checks += 1
                    if check['count'] == 0:
                        report.append(dict(net=str(net), layer=str(layer), old=old, new=proposed,
                                           removed_segments=hi-lo, new_segments=len(proposed)-1))
                        changes += 1; accepted = True
                        (board.parent/'trace-style-proposals.json').write_text(json.dumps(report, indent=2)+'\n')
                        print('Simplified', layer, net, hi-lo, '->', len(proposed)-1, flush=True)
                        break
                    board.write_text(original)
    if not changes:
        break
(board.parent/'trace-style-proposals.json').write_text(json.dumps(report, indent=2)+'\n')
print('Accepted', len(report), 'clearance-checked chain simplifications', flush=True)
