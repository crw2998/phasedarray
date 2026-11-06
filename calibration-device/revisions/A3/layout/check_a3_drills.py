#!/usr/bin/env python3
"""Measure every plated via drill against actual SMT paste apertures, even on its own net."""
from pathlib import Path
import os,sys,math,json
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'generator'))
from sexpr import *
p=Path(os.environ.get('A3_BOARD',str(root/'hardware/cal-source-a3.kicad_pcb')));b=parse(p.read_text());apertures=[];vias=[]
def val(obj,key,default=0):
 q=child(obj,key);return float(q[1])if q else default
for f in children(b,'footprint'):
 rf=str(next(v[2]for v in children(f,'property')if v[1]=='Reference'));at=child(f,'at');x,y=map(float,at[1:3]);angle=math.radians(float(at[3])if len(at)>3 else 0)
 for q in children(f,'pad'):
  if not any('Paste'in str(v)for v in child(q,'layers')[1:]):continue
  at=child(q,'at');lx,ly=map(float,at[1:3]);gx=x+lx*math.cos(angle)+ly*math.sin(angle);gy=y-lx*math.sin(angle)+ly*math.cos(angle);theta=math.radians(float(at[3])if len(at)>3 else 0)
  sz=child(q,'size');margin=val(q,'solder_paste_margin',val(f,'solder_paste_margin'));ratio=val(q,'solder_paste_margin_ratio',val(f,'solder_paste_margin_ratio'));w=float(sz[1])*(1+ratio)+2*margin;h=float(sz[2])*(1+ratio)+2*margin
  shape=str(q[3]);r=val(q,'roundrect_rratio')*min(w,h)if shape=='roundrect'else min(w,h)/2 if shape in ['oval','circle']else 0
  assert shape in ['rect','roundrect','oval','circle','custom'],(rf,q[1],shape)
  polys=[]
  if shape=='custom':
   assert margin==0 and ratio==0, 'Custom paste offsets need an explicit geometry implementation'
   for z in children(child(q,'primitives'),'gr_poly'):
    assert val(z,'width')==0 and child(z,'fill')[1]=='yes'
    polys.append([tuple(map(float,v[1:3]))for v in children(child(z,'pts'),'xy')])
  apertures.append(dict(ref=rf+'.'+str(q[1]),xy=[gx,gy],theta=theta,w=w,h=h,r=r,shape=shape,polys=polys))
for q in children(b,'via'):
 at=child(q,'at');vias.append(dict(xy=list(map(float,at[1:3])),drill=val(q,'drill'),size=val(q,'size'),net=str(child(q,'net')[-1])))
def gap(v,a):
 dx=v['xy'][0]-a['xy'][0];dy=v['xy'][1]-a['xy'][1];c=math.cos(a['theta']);s=math.sin(a['theta']);px=dx*c-dy*s;py=dx*s+dy*c;x=abs(px);y=abs(py);qx=x-(a['w']/2-a['r']);qy=y-(a['h']/2-a['r']);distance=math.hypot(max(qx,0),max(qy,0))+min(max(qx,qy),0)-a['r']
 for poly in a['polys']:
  inside=False;edge_distance=1e9
  for (x1,y1),(x2,y2) in zip(poly,poly[1:]+poly[:1]):
   if(y1>py)!=(y2>py)and px<(x2-x1)*(py-y1)/(y2-y1)+x1:inside=not inside
   ux=x2-x1;uy=y2-y1;den=ux*ux+uy*uy;t=max(0,min(1,((px-x1)*ux+(py-y1)*uy)/den))if den else 0
   edge_distance=min(edge_distance,math.hypot(px-x1-t*ux,py-y1-t*uy))
  distance=min(distance,-edge_distance if inside else edge_distance)
 return distance-v['drill']/2
nearest=[]
for v in vias:
 g,a=min(((gap(v,a),a)for a in apertures),key=lambda z:z[0])
 nearest.append(dict(**v,paste=a['ref'],gap_mm=round(g,8)))
problems=[v for v in nearest if v['gap_mm']<.199999]
annulus=[v for v in vias if(v['size']-v['drill'])/2<.129999]
report=dict(passed=not problems and not annulus,via_drills_checked=len(vias),paste_apertures_checked=len(apertures),minimum_gap_mm=min(v['gap_mm']for v in nearest),required_gap_mm=.2,minimum_annulus_mm=min((v['size']-v['drill'])/2 for v in vias),nearest=sorted(nearest,key=lambda v:v['gap_mm'])[:15],problems=problems,annulus_problems=annulus,scope='All actual paste-bearing pads, including paste-only EP apertures and same-net vias. Test pads have no paste. Global via tenting must also be preserved.')
print(json.dumps(report,indent=2));assert report['passed'],'A drill crowds or intersects paste, or annulus is below rule'
