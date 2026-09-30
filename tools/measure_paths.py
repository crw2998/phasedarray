#!/usr/bin/env python3
"""Conservative copper-centerline path measurement on a KiCad9 check copy.

Handles straight segments, through vias, and pads. It does not infer connections
through filled planes, IC internals, or components. Explicit resistor bridges
are optional. Run official DRC separately; this is a length audit, not DRC.
"""
import heapq
import json
import math
import sys
from pathlib import Path
import pcbnew
sys.path.insert(0, str(Path(__file__).resolve().parent/'pythonlib'))
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, unary_union


def xy(v):
    return (v.x / 1e6, v.y / 1e6)


def main():
    board = pcbnew.LoadBoard(sys.argv[1])
    queries = json.load(open(sys.argv[2]))
    pads = {}
    for fp in board.GetFootprints():
        for p in fp.Pads():
            if p.GetNumber():
                pads.setdefault(fp.GetReference()+'.'+p.GetNumber(), []).append(p)
    netids = set()
    for q in queries:
        for endpoint in [q['from'], q['to'], *[p for b in q.get('bridges', []) for p in b]]:
            netids.update(p.GetNetCode() for p in pads[endpoint])
    graph = {}
    def add(a, b, length, kind, width=None):
        graph.setdefault(a, []).append((b, length, kind, width))
        graph.setdefault(b, []).append((a, length, kind, width))
    def node(n, layer, p):
        return (n, layer, round(p[0], 6), round(p[1], 6))
    segments, vias = [], []
    for t in board.GetTracks():
        if t.GetNetCode() not in netids:
            continue
        if isinstance(t, pcbnew.PCB_VIA):
            vias.append(t)
        elif isinstance(t, pcbnew.PCB_ARC):
            raise RuntimeError('Arc path measurement not implemented; inspect arc lengths separately')
        else:
            segments.append((t.GetNetCode(), t.GetLayer(), xy(t.GetStart()), xy(t.GetEnd()), t.GetWidth()/1e6))
    lines = [LineString([a,b]) for n,layer,a,b,width in segments]
    cuts = [{0.0, line.length} for line in lines]
    def cut(i, point):
        u=lines[i].project(point)
        cuts[i].add(u)
        q=tuple(lines[i].interpolate(u).coords[0])
        n,layer,*_=segments[i]
        return node(n,layer,q),q
    # Actual copper contact can occur at a pad/via edge or between non-coincident
    # trace centerlines. Add projected cuts and conservative center-to-contact
    # spans, rather than requiring exact endpoint equality.
    for i,(n,layer,a,b,width) in enumerate(segments):
        for j in range(i):
            nn,ll,aa,bb,ww=segments[j]
            if (n,layer)!=(nn,ll) or lines[i].distance(lines[j]) > (width+ww)/2+1e-6:
                continue
            p,q=nearest_points(lines[i],lines[j])
            ni,pi=cut(i,p);nj,pj=cut(j,q)
            add(ni,nj,math.dist(pi,pj),'trace-contact-span')
    thickness = board.GetDesignSettings().GetBoardThickness()/1e6
    for v in vias:
        n,p = v.GetNetCode(),xy(v.GetPosition())
        add(node(n,pcbnew.F_Cu,p),node(n,pcbnew.B_Cu,p),thickness,'via')
        for i,(nn,layer,a,b,width) in enumerate(segments):
            if nn!=n or lines[i].distance(Point(p)) > (v.GetWidth(layer)/1e6+width)/2+1e-6:
                continue
            if layer not in (pcbnew.F_Cu,pcbnew.B_Cu):
                raise RuntimeError('Inner-layer signal via depth requires a stackup-specific measurement')
            ni,pi=cut(i,Point(p))
            add(node(n,layer,p),ni,math.dist(p,pi),'via-center-contact')
    for name, group in pads.items():
        for p in group:
            if p.GetNetCode() not in netids:
                continue
            poly_cache={}
            def pad_shape(layer):
                if layer not in poly_cache:
                    poly=pcbnew.SHAPE_POLY_SET()
                    p.TransformShapeToPolygon(poly,layer,0,1000,pcbnew.ERROR_INSIDE)
                    shapes=[]
                    for k in range(poly.OutlineCount()):
                        outline=poly.COutline(k)
                        holes=[[xy(poly.CHole(k,h).CPoint(j))
                                for j in range(poly.CHole(k,h).PointCount())]
                               for h in range(poly.HoleCount(k))]
                        shapes.append(Polygon([xy(outline.CPoint(j)) for j in range(outline.PointCount())],holes))
                    poly_cache[layer]=unary_union(shapes)
                return poly_cache[layer]
            # A via annulus may touch a land without a separate connecting
            # segment, while its drill remains safely outside that land.
            # This occurs at U42.3 in candidate A and is valid copper contact.
            for v in vias:
                if v.GetNetCode()!=p.GetNetCode():
                    continue
                center=xy(v.GetPosition())
                for layer in (pcbnew.F_Cu,pcbnew.B_Cu):
                    if not p.IsOnLayer(layer) or not v.IsOnLayer(layer):
                        continue
                    if pad_shape(layer).distance(Point(center)) <= v.GetWidth(layer)/2e6+1e-6:
                        add(('pad',name),node(p.GetNetCode(),layer,center),
                            math.dist(xy(p.GetPosition()),center),'pad-via-contact')
            for i,(n,layer,a,b,width) in enumerate(segments):
                if n!=p.GetNetCode() or not p.IsOnLayer(layer):
                    continue
                shape=pad_shape(layer)
                if shape.distance(lines[i]) > width/2+1e-6:
                    continue
                # The nearest centerline point to the pad center is used when
                # contained; otherwise use the closest polygon/trace contact.
                center=Point(xy(p.GetPosition()))
                projection=lines[i].interpolate(lines[i].project(center))
                if shape.distance(projection)>width/2+1e-6:
                    _,projection=nearest_points(shape,lines[i])
                ni,pi=cut(i,projection)
                add(('pad',name),ni,math.dist(xy(p.GetPosition()),pi),'pad-center')
    for i,(n,layer,a,b,width) in enumerate(segments):
        positions=[tuple(lines[i].interpolate(u).coords[0])for u in sorted(cuts[i])]
        for p,r in zip(positions,positions[1:]):
            add(node(n,layer,p),node(n,layer,r),math.dist(p,r),board.GetLayerName(layer),width)
    results=[]
    for q in queries:
        temporary=[]
        for a,b in q.get('bridges',[]):
            an,bn=('pad',a),('pad',b)
            length=math.dist(xy(pads[a][0].GetPosition()),xy(pads[b][0].GetPosition()))
            add(an,bn,length,'component-pad-span')
            temporary.extend((an,bn))
        start,end=('pad',q['from']),('pad',q['to'])
        queue=[(0,0,start,[])]; serial=0; best={}
        answer=None
        while queue:
            length,_,here,path=heapq.heappop(queue)
            if here in best:
                continue
            best[here]=length
            if here==end:
                kinds={};widths={}
                for distance,kind,width in path:
                    kinds[kind]=kinds.get(kind,0)+distance
                    if width is not None:
                        widths[f'{width:.3f}']=widths.get(f'{width:.3f}',0)+distance
                answer={'length_mm':round(length,6),'length_by_kind_mm':{k:round(v,6)for k,v in kinds.items()},
                        'via_transitions':sum(k=='via'for _,k,_ in path),
                        'trace_length_by_width_mm':{k:round(v,6)for k,v in sorted(widths.items())}}
                break
            for there,distance,kind,width in graph.get(here,[]):
                if there not in best:
                    serial+=1;heapq.heappush(queue,(length+distance,serial,there,path+[(distance,kind,width)]))
        results.append({**q,'result':answer})
        for p in temporary:
            graph[p]=[v for v in graph[p]if v[2]!='component-pad-span']
    print(json.dumps({'board':sys.argv[1],'method':__doc__,'paths':results},indent=2))


if __name__=='__main__':
    main()
