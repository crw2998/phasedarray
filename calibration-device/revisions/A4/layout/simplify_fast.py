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
import numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'generator'))
from sexpr import A, parse, dump, child, children
def distseg(x,y,a,b,c,d):
    dx,dy=c-a,d-b
    f=max(0,min(1,((x-a)*dx+(y-b)*dy)/(dx*dx+dy*dy))) if dx*dx+dy*dy else 0
    return math.hypot(x-a-f*dx,y-b-f*dy)

def inside(x,y,ps):
    yes=False;j=len(ps)-1
    for i in range(len(ps)):
        a,b=ps[j],ps[i]
        if (a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:yes=not yes
        j=i
    return yes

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
        if child(s,'locked') or A('locked') in s:continue
        grouped[(child(s, 'net')[-1], child(s, 'layer')[1], child(s, 'width')[1])].append(s)
    changes = 0
    for (net, layer, width), ss in grouped.items():
        if 'USB_DP' in str(net) or 'USB_DN' in str(net): continue
        if str(net) == 'GND': continue
        adjacency = collections.defaultdict(list)
        for i, s in enumerate(ss):
            adjacency[point(s, 'start')].append(i)
            adjacency[point(s, 'end')].append(i)
        protected = set(vias)
        for p in adjacency:
            if any(math.dist(p,q)<.301 for q in vias):protected.add(p)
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
        # Retain short pad departure necks so aligned pad entries stay aligned.
        pad_nodes=set()
        for point_xy in adjacency:
            for land in pads:
                if land['net']!=net or layer not in land['layers']:continue
                xx,yy=land['at'];ww,hh=land['size_mm'];aa=math.radians(land.get('rotation',0))
                lx=(point_xy[0]-xx)*math.cos(aa)+(point_xy[1]-yy)*math.sin(aa)
                ly=-(point_xy[0]-xx)*math.sin(aa)+(point_xy[1]-yy)*math.cos(aa)
                if abs(lx)<=ww/2+1e-5 and abs(ly)<=hh/2+1e-5:pad_nodes.add(point_xy)
        for segment in ss:
            aa,zz=point(segment,'start'),point(segment,'end')
            if aa in pad_nodes or zz in pad_nodes:protected.update((aa,zz))
        # Conservative prefilter. The final pcbr conflict check remains authoritative.
        foreign_lines=[]; foreign_vias=[]; foreign_pads=[]
        for v in children(b,'segment'):
            if child(v,'layer')[1]==layer and child(v,'net')[-1]!=net:
                foreign_lines.append((*point(v,'start'),*point(v,'end'),float(child(v,'width')[1])/2))
        for v in children(b,'via'):
            if child(v,'net')[-1]!=net:foreign_vias.append((*point(v,'at'),float(child(v,'size')[1])/2))
        for p in pads:
            if p['net']!=net and layer in p['layers']:foreign_pads.append(p['bbox_mm'])
        fl=np.array(foreign_lines,dtype=float);fv=np.array(foreign_vias,dtype=float);fp=np.array(foreign_pads,dtype=float)
        def maybe_clear(pts):
            query=[]
            for a,z in zip(pts,pts[1:]):
                count=max(1,math.ceil(math.dist(a,z)/.04))
                query.extend((a[0]+(z[0]-a[0])*i/count,a[1]+(z[1]-a[1])*i/count)for i in range(count+1))
            qq=np.array(query);x,y=qq[:,0,None],qq[:,1,None]
            margin=.15+float(width)/2+.003
            if len(fl):
                dx,dy=fl[:,2]-fl[:,0],fl[:,3]-fl[:,1];den=dx*dx+dy*dy
                t=np.clip(((x-fl[:,0])*dx+(y-fl[:,1])*dy)/np.maximum(den,1e-20),0,1)
                if np.any((x-fl[:,0]-t*dx)**2+(y-fl[:,1]-t*dy)**2<(margin+fl[:,4])**2):return False
            if len(fv) and np.any((x-fv[:,0])**2+(y-fv[:,1])**2<(margin+fv[:,2])**2):return False
            if len(fp):
                dx=np.maximum(np.maximum(fp[:,0]-x,0),x-fp[:,2]);dy=np.maximum(np.maximum(fp[:,1]-y,0),y-fp[:,3])
                if np.any(dx*dx+dy*dy<margin*margin):return False
            return True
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
                    if not maybe_clear(proposed):continue
                    original = board.read_text(); current = parse(original)
                    prohibited=[]
                    for zone in children(current,'zone'):
                        ko=child(zone,'keepout'); la=child(zone,'layers') or child(zone,'layer')
                        if ko and la and layer in la and child(ko,'tracks') and child(ko,'tracks')[1]=='not_allowed':
                            prohibited.append([tuple(map(float,q[1:3])) for q in children(child(child(zone,'polygon'),'pts'),'xy')])
                    bad=False
                    for aa,zz in zip(proposed,proposed[1:]):
                        samples=max(2,math.ceil(math.dist(aa,zz)/.05))
                        for jj in range(samples+1):
                            xx=aa[0]+(zz[0]-aa[0])*jj/samples; yy=aa[1]+(zz[1]-aa[1])*jj/samples
                            if any(inside(xx,yy,po) or any(distseg(xx,yy,*v,*po[(kk+1)%len(po)])<float(width)/2+.01 for kk,v in enumerate(po)) for po in prohibited):bad=True;break
                        if bad:break
                    if bad:continue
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
                        (board.parent/'fast-style-proposals.json').write_text(json.dumps(report, indent=2)+'\n')
                        print('Simplified', layer, net, hi-lo, '->', len(proposed)-1, flush=True)
                        break
                    board.write_text(original)
    if not changes:
        break
(board.parent/'fast-style-proposals.json').write_text(json.dumps(report, indent=2)+'\n')
print('Accepted', len(report), 'clearance-checked chain simplifications', flush=True)
