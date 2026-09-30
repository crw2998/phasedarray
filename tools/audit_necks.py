#!/usr/bin/env python3
"""Screen physical signal/power copper for narrow joins missed by track-width DRC.

Erodes the union of tracks, pads, vias and filled zones by half a chosen minimum
width, with a 2 um diameter allowance for polygon approximation. Splitting of an
original connected region identifies a neck for review. This is a geometric
screen, not an etch/process guarantee or a substitute for official DRC.
Unnamed/unconnected copper and GND pours are excluded; ground-plane thermal
and return-path integrity require their separate fabrication/placement audits.

Usage: audit_necks.py KICAD9_PCB [MINIMUM_WIDTH_MM=0.127]
"""
import json
import math
from pathlib import Path
import sys
import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent/'pythonlib'))
from shapely.geometry import Point, LineString, Polygon
from shapely.ops import unary_union, nearest_points

def xy(p):
    return (p.x/1e6, p.y/1e6)

def polygons(shape):
    result = []
    for i in range(shape.OutlineCount()):
        def points(c):
            return [xy(c.CPoint(j)) for j in range(c.PointCount())]
        p = Polygon(points(shape.COutline(i)),
                    [points(shape.CHole(i,h)) for h in range(shape.HoleCount(i))])
        if not p.is_valid:
            p = p.buffer(0)
        result.append(p)
    return result

def parts(shape):
    if shape.is_empty:
        return []
    if shape.geom_type == 'Polygon':
        return [shape]
    return [p for p in shape.geoms if p.geom_type == 'Polygon']

board = pcbnew.LoadBoard(sys.argv[1])
minimum = float(sys.argv[2]) if len(sys.argv)>2 else .127
radius = (minimum-.002)/2
rows = []
regions_checked = 0
for layer in [pcbnew.F_Cu, pcbnew.B_Cu]:
    nets = {}
    def add(net, shape):
        if net and net != 'GND' and not net.startswith('unconnected-'):
            nets.setdefault(net, []).append(shape)
    for t in board.GetTracks():
        if not t.IsOnLayer(layer):
            continue
        if isinstance(t, pcbnew.PCB_VIA):
            shape = Point(xy(t.GetPosition())).buffer(t.GetWidth(layer)/2e6,quad_segs=128)
            shape = shape.difference(Point(xy(t.GetPosition())).buffer(t.GetDrillValue()/2e6,quad_segs=128))
        elif isinstance(t, pcbnew.PCB_ARC):
            raise RuntimeError('Arc copper requires a polygon adapter')
        else:
            shape = LineString([xy(t.GetStart()),xy(t.GetEnd())]).buffer(t.GetWidth()/2e6,quad_segs=128)
        add(t.GetNetname(), shape)
    for f in board.GetFootprints():
        for p in f.Pads():
            if not p.IsOnLayer(layer):
                continue
            shape = pcbnew.SHAPE_POLY_SET()
            p.TransformShapeToPolygon(shape,layer,0,500,pcbnew.ERROR_INSIDE)
            copper = unary_union(polygons(shape))
            drill = p.GetDrillSize()
            if drill.x:
                at = xy(p.GetPosition())
                if drill.x == drill.y:
                    hole = Point(at).buffer(drill.x/2e6,quad_segs=128)
                else:
                    # Transform an oval drill using its pad orientation.
                    length = abs(drill.x-drill.y)/2e6
                    angle = math.radians(p.GetOrientationDegrees())
                    if drill.y>drill.x:
                        angle += math.pi/2
                    a = (at[0]+length/2*math.cos(angle),at[1]-length/2*math.sin(angle))
                    b = (at[0]-length/2*math.cos(angle),at[1]+length/2*math.sin(angle))
                    hole = LineString([a,b]).buffer(min(drill.x,drill.y)/2e6,quad_segs=128)
                copper = copper.difference(hole)
            add(p.GetNetname(),copper)
    for z in board.Zones():
        if not z.GetIsRuleArea() and z.IsOnLayer(layer):
            for p in polygons(z.GetFilledPolysList(layer)):
                add(z.GetNetname(),p)
    for net, shapes in nets.items():
        for region in parts(unary_union(shapes)):
            regions_checked += 1
            shrunken = parts(region.buffer(-radius,quad_segs=64))
            # Ignore vanishing polygon crumbs; they do not establish a conductor.
            shrunken = [p for p in shrunken if p.area>.00001]
            if len(shrunken)<2:
                continue
            links=[]
            for i,p in enumerate(shrunken):
                nearest = min((q for j,q in enumerate(shrunken) if j!=i),key=p.distance)
                a,b=nearest_points(p,nearest)
                location=[round((a.x+b.x)/2,6),round((a.y+b.y)/2,6)]
                if location not in [l['at_mm'] for l in links]:
                    links.append({'at_mm':location,'eroded_region_separation_mm':round(p.distance(nearest),6)})
            rows.append({'net':net,'layer':board.GetLayerName(layer),
                         'original_region_bounds_mm':list(region.bounds),
                         'regions_after_inset':len(shrunken),'suspected_necks':links})
print(json.dumps({'board':sys.argv[1],'method':__doc__,
                  'minimum_width_mm':minimum,'erosion_radius_mm':radius,
                  'connected_regions_checked':regions_checked,
                  'narrow_join_review':rows},indent=2))
