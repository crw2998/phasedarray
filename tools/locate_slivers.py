#!/usr/bin/env python3
"""Locate acute copper tips for manual review; not an official DRC replacement."""
import json,sys,math
from pathlib import Path
import pcbnew
sys.path.insert(0,str(Path(__file__).resolve().parent/'pythonlib'))
from shapely.geometry import Polygon
from shapely.ops import unary_union

def xy(p):return(p.x/1e6,p.y/1e6)
def contour(c):return [xy(c.CPoint(i)) for i in range(c.PointCount())]
def polys(s):
 out=[]
 for i in range(s.OutlineCount()):
  p=Polygon(contour(s.COutline(i)),[contour(s.CHole(i,j)) for j in range(s.HoleCount(i))])
  if not p.is_valid:p=p.buffer(0)
  out.append(p)
 return out
b=pcbnew.LoadBoard(sys.argv[1]);result=[]
for layer in [pcbnew.F_Cu,pcbnew.B_Cu]:
 shapes=[]
 for z in b.Zones():
  if not z.GetIsRuleArea() and z.IsOnLayer(layer):shapes.extend(polys(z.GetFilledPolysList(layer)))
 for t in [*b.GetTracks(),*[p for f in b.GetFootprints() for p in f.Pads()]]:
  if not t.IsOnLayer(layer):continue
  s=pcbnew.SHAPE_POLY_SET();t.TransformShapeToPolygon(s,layer,0,1000,pcbnew.ERROR_INSIDE);shapes.extend(polys(s))
 union=unary_union(shapes)
 for p in ([union] if union.geom_type=='Polygon' else union.geoms):
  pts=list(p.exterior.coords)[:-1];n=len(pts);sign=1 if p.exterior.is_ccw else -1
  for i,q in enumerate(pts):
   a=pts[(i-1)%n];c=pts[(i+1)%n];u=(a[0]-q[0],a[1]-q[1]);v=(c[0]-q[0],c[1]-q[1]);lu=math.hypot(*u);lv=math.hypot(*v)
   if min(lu,lv)<.0008 or math.dist(a,c)<.08:continue
   dot=(u[0]*v[0]+u[1]*v[1])/(lu*lv)
   convex=-(u[0]*v[1]-u[1]*v[0])*sign>0
   if convex and dot>math.cos(math.radians(20)) and dot<1-1e-9:
    result.append({'layer':b.GetLayerName(layer),'at_mm':q,'angle_deg':math.degrees(math.acos(dot)),'arms_mm':[lu,lv]})
print(json.dumps(result,indent=2))
