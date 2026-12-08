#!/usr/bin/env python3
"""Check every plated via/slot drill against actual paste, including same-net apertures."""
from pathlib import Path
import os,sys,math,json,re
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'generator'))
from sexpr import parse,child,children
board=Path(os.environ.get('A4_BOARD',str(root/'hardware/cal-source-a4.kicad_pcb')))
b=parse(board.read_text());apertures=[];holes=[]
def val(q,k,default=0):
 x=child(q,k);return float(x[1])if x else default
def world(f,p):
 a=child(f,'at');x,y=map(float,a[1:3]);t=math.radians(float(a[3])if len(a)>3 else 0);u,v=map(float,child(p,'at')[1:3])
 return(x+u*math.cos(t)+v*math.sin(t),y-u*math.sin(t)+v*math.cos(t))
def addhole(owner,xy,dims,theta,copper,kind,net):
 w,h=dims;r=min(w,h)/2;u,v=((w-h)/2,0)if w>h else(0,(h-w)/2)
 c,s=math.cos(theta),math.sin(theta);dx,dy=u*c+v*s,-u*s+v*c
 holes.append(dict(owner=owner,xy=xy,drill_mm=list(dims),radius=r,endpoints=[(xy[0]-dx,xy[1]-dy),(xy[0]+dx,xy[1]+dy)],annulus=min((copper[0]-w)/2,(copper[1]-h)/2),kind=kind,net=net))
for f in children(b,'footprint'):
 ref=str(next(v[2]for v in children(f,'property')if v[1]=='Reference'))
 for p in children(f,'pad'):
  xy=world(f,p);a=child(p,'at');theta=math.radians(float(a[3])if len(a)>3 else 0);size=list(map(float,child(p,'size')[1:3]));n=child(p,'net');net=str(n[-1])if n else''
  dr=child(p,'drill')
  if dr and p[2]=='thru_hole':
   dims=[float(v)for v in dr[1:]if re.fullmatch(r'[-+0-9.eE]+',str(v))]
   if len(dims)==1:dims*=2
   assert len(dims)==2,(ref,dr)
   addhole(ref+'.'+str(p[1]),xy,dims,theta,size,'plated component slot'if dims[0]!=dims[1]else'plated component hole',net)
  if not any('Paste'in str(v)for v in child(p,'layers')[1:]):continue
  margin=val(p,'solder_paste_margin',val(f,'solder_paste_margin'));ratio=val(p,'solder_paste_margin_ratio',val(f,'solder_paste_margin_ratio'));w,h=[z*(1+ratio)+2*margin for z in size];shape=str(p[3]);r=val(p,'roundrect_rratio')*min(w,h)if shape=='roundrect'else min(w,h)/2 if shape in ['oval','circle']else 0
  assert shape in ['rect','roundrect','oval','circle','custom'],(ref,p[1],shape)
  polys=[]
  if shape=='custom':
   assert margin==ratio==0,'Custom paste offsets require explicit geometry'
   for z in children(child(p,'primitives'),'gr_poly'):
    assert val(z,'width')==0 and child(z,'fill')[1]=='yes'
    polys.append([tuple(map(float,q[1:3]))for q in children(child(z,'pts'),'xy')])
  apertures.append(dict(ref=ref+'.'+str(p[1]),xy=xy,theta=theta,w=w,h=h,r=r,polys=polys))
for p in children(b,'via'):
 xy=tuple(map(float,child(p,'at')[1:3]));d=val(p,'drill');s=val(p,'size');addhole('via',xy,[d,d],0,[s,s],'via',str(child(p,'net')[-1]))
def pseg(p,a,z):
 dx,dy=z[0]-a[0],z[1]-a[1];den=dx*dx+dy*dy;t=max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/den))if den else 0
 return math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)
def cross(a,z,p):return(z[0]-a[0])*(p[1]-a[1])-(z[1]-a[1])*(p[0]-a[0])
def segdist(a,z,c,d):
 azc,azd,cda,cdz=cross(a,z,c),cross(a,z,d),cross(c,d,a),cross(c,d,z)
 if azc*azd<0 and cda*cdz<0:return 0
 return min(pseg(a,c,d),pseg(z,c,d),pseg(c,a,z),pseg(d,a,z))
def inside(p,poly):
 result=False
 for a,z in zip(poly,poly[1:]+poly[:1]):
  if pseg(p,a,z)<1e-12:return True
  if(a[1]>p[1])!=(z[1]>p[1])and p[0]<(z[0]-a[0])*(p[1]-a[1])/(z[1]-a[1])+a[0]:result=not result
 return result
def segpoly(a,z,poly):
 if inside(a,poly)or inside(z,poly):return 0
 return min(segdist(a,z,c,d)for c,d in zip(poly,poly[1:]+poly[:1]))
def gap(hole,paste):
 c,s=math.cos(paste['theta']),math.sin(paste['theta']);ends=[]
 for x,y in hole['endpoints']:
  dx,dy=x-paste['xy'][0],y-paste['xy'][1];ends.append((dx*c-dy*s,dx*s+dy*c))
 hw=max(0,paste['w']/2-paste['r']);hh=max(0,paste['h']/2-paste['r']);core=[(-hw,-hh),(hw,-hh),(hw,hh),(-hw,hh)];a,z=ends
 distance=segpoly(a,z,core)-paste['r']
 for poly in paste['polys']:distance=min(distance,segpoly(a,z,poly))
 return distance-hole['radius']
# Exact geometric boundary checks: circles, slots, and diagonal separation.
assert abs(segpoly((0,0),(0,0),[(.5,-.5),(1.5,-.5),(1.5,.5),(.5,.5)])-.5)<1e-12
assert segpoly((-.5,0),(.5,0),[(.5,-.5),(1.5,-.5),(1.5,.5),(.5,.5)])==0
assert abs(segdist((0,0),(1,1),(0,1),(1,0)))<1e-12
assert abs(segdist((0,0),(1,0),(2,1),(2,2))-math.sqrt(2))<1e-12
assert len(children(b,'footprint'))==95 and len(apertures)>200 and holes
nearest=[]
for h in holes:
 g,p=min(((gap(h,p),p)for p in apertures),key=lambda q:q[0]);nearest.append(dict(owner=h['owner'],kind=h['kind'],xy=list(h['xy']),drill_mm=h['drill_mm'],net=h['net'],paste=p['ref'],gap_mm=round(g,8),annulus_mm=round(h['annulus'],8)))
problems=[q for q in nearest if q['gap_mm']<.199999];annulus=[q for q in nearest if q['annulus_mm']<.129999]
r=dict(passed=not problems and not annulus,via_drills_checked=sum(h['kind']=='via'for h in holes),plated_component_drills_checked=sum(h['kind']!='via'for h in holes),paste_apertures_checked=len(apertures),minimum_gap_mm=min(q['gap_mm']for q in nearest),required_gap_mm=.2,minimum_annulus_mm=min(h['annulus']for h in holes),nearest=sorted(nearest,key=lambda q:q['gap_mm'])[:20],problems=problems,annulus_problems=annulus,scope='Exact circle/capsule drill distance to actual rectangular/rounded/custom-polygon paste apertures, including same-net holes and four HRO plated shell slots. NPTH-to-copper and all electrical clearances are independently checked by native DRC.')
print(json.dumps(r,indent=2));assert r['passed'],'A plated drill crowds paste or violates minimum annulus'
