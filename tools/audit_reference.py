#!/usr/bin/env python3
"""Screen final signal reference coverage and via drill/paste intersections.

Coverage is a geometric centerline screen, not a field solver. Small gaps at
signal antipads are expected and need local return vias. DRC remains separate.
"""
import json
import sys
from pathlib import Path
import pcbnew
sys.path.insert(0,str(Path(__file__).resolve().parent/'pythonlib'))
from shapely.geometry import Polygon, Point, LineString
from shapely.ops import unary_union


def xy(p): return (p.x/1e6,p.y/1e6)
def contour(c): return [xy(c.CPoint(j))for j in range(c.PointCount())]
def polys(s):
    out=[]
    for i in range(s.OutlineCount()):
        p=Polygon(contour(s.COutline(i)),[contour(s.CHole(i,j))for j in range(s.HoleCount(i))])
        if not p.is_valid:p=p.buffer(0)
        out.append(p)
    return out

b=pcbnew.LoadBoard(sys.argv[1])
queries=json.load(open(sys.argv[2]))
pads={f.GetReference()+'.'+p.GetNumber():p for f in b.GetFootprints()for p in f.Pads()if p.GetNumber()}
netids=set()
for q in queries:
    for endpoint in [q['from'],q['to'],*[p for pair in q.get('bridges',[])for p in pair]]:
        netids.add(pads[endpoint].GetNetCode())
layers=list(b.GetEnabledLayers().CuStack())
reference={pcbnew.F_Cu:layers[1],pcbnew.B_Cu:layers[-2]}
ground={}
for layer in set(reference.values()):
    shapes=[]
    for zone in b.Zones():
        if zone.GetNetname()=='GND' and zone.IsOnLayer(layer) and not zone.GetIsRuleArea():
            shapes.extend(polys(zone.GetFilledPolysList(layer)))
    ground[layer]=unary_union(shapes)
coverage=[]
for t in b.GetTracks():
    if isinstance(t,pcbnew.PCB_VIA) or t.GetNetCode()not in netids:
        continue
    if isinstance(t,pcbnew.PCB_ARC):raise RuntimeError('Arc reference audit not implemented')
    if t.GetLayer()not in reference:raise RuntimeError('Critical signal routed on inner layer')
    line=LineString([xy(t.GetStart()),xy(t.GetEnd())])
    layer=reference[t.GetLayer()]
    missing=line.difference(ground[layer])
    if missing.length>0.0001:
        coverage.append({'net':t.GetNetname(),'layer':b.GetLayerName(t.GetLayer()),
                         'reference_layer':b.GetLayerName(layer),
                         'start_mm':xy(t.GetStart()),'end_mm':xy(t.GetEnd()),
                         'uncovered_centerline_mm':round(missing.length,5)})
paste=[]
smt_copper=[]
for f in b.GetFootprints():
    for p in f.Pads():
        if p.GetAttribute()==pcbnew.PAD_ATTRIB_SMD:
            for layer in [pcbnew.F_Cu,pcbnew.B_Cu]:
                if not p.IsOnLayer(layer):continue
                shape=pcbnew.SHAPE_POLY_SET()
                p.TransformShapeToPolygon(shape,layer,0,1000,pcbnew.ERROR_OUTSIDE)
                smt_copper.append((f.GetReference(),p.GetNumber(),layer,unary_union(polys(shape))))
        for layer in [pcbnew.F_Paste,pcbnew.B_Paste]:
            if not p.IsOnLayer(layer):continue
            shape=pcbnew.SHAPE_POLY_SET()
            margin=p.GetSolderPasteMargin(layer)
            # The larger XY expansion gives a conservative envelope when a
            # ratio creates unequal margins. Exact Gerbers settle flagged hits.
            p.TransformShapeToPolygon(shape,layer,max(margin.x,margin.y),1000,pcbnew.ERROR_OUTSIDE)
            paste.append((f.GetReference(),p.GetNumber(),layer,unary_union(polys(shape))))
hits=[]
copper_hits=[]
for via in b.GetTracks():
    if not isinstance(via,pcbnew.PCB_VIA):continue
    disk=Point(xy(via.GetPosition())).buffer(via.GetDrillValue()/2e6)
    for ref,pad,layer,shape in paste:
        if disk.intersection(shape).area>1e-7:
            hits.append({'via_mm':xy(via.GetPosition()),'net':via.GetNetname(),
                         'paste_pad':ref+'.'+pad,'layer':b.GetLayerName(layer)})
    for ref,pad,layer,shape in smt_copper:
        if disk.intersection(shape).area>1e-7:
            copper_hits.append({'via_mm':xy(via.GetPosition()),'net':via.GetNetname(),
                                'SMT_pad':ref+'.'+pad,'layer':b.GetLayerName(layer)})
print(json.dumps({'board':sys.argv[1],'method':__doc__,
                  'GND_filled_area_mm2':{b.GetLayerName(k):round(v.area,3)for k,v in ground.items()},
                  'signal_reference_gaps':coverage,'via_drill_intersects_paste':hits,
                  'via_drill_intersects_SMT_copper':copper_hits},indent=2))
