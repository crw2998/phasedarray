#!/usr/bin/env python3
"""Conservative package envelopes, not copper/courtyard boxes, for enclosure review."""
import hashlib,json,math
from pathlib import Path
from sexpr import parse,child,children
root=Path(__file__).resolve().parents[1];path=root/'hardware/cal-source-a2.kicad_pcb';b=parse(path.read_text());components=[];probes=[];baffle=[]
for f in children(b,'footprint'):
 ref=next(x[2]for x in children(f,'property')if x[1]=='Reference');at=child(f,'at');x,y=map(float,at[1:3]);rot=float(at[3])if len(at)>3 else 0;side=child(f,'layer')[1];fp=f[1]
 if ref.startswith('TP'):
  probes.append(dict(ref=str(ref),xy=[x,y],diameter_mm=1,net=child(children(f,'pad')[0],'net')[-1]));continue
 if ref in ['C1','C2','C3']:size=(3.4,2.7,2.8)
 elif ref in ['C10','C11','C12']:size=(7.6,4.5,3.1)
 elif ref=='BT1':size=(25.4,20,4.22)
 elif ref=='LS1':size=(15.2,15.2,4.6)
 elif ref=='U1':size=(10.2,16.2,2.4)
 elif ref in ['U2','Q1']:size=(3.1,2.5,1.2)
 elif ref=='U3':size=(2.6,2.6,.8)
 elif ref=='U4':size=(2.1,2.1,.6)
 elif ref=='U5':size=(2.4,2.3,1.1)
 elif ref=='Y1':size=(2.1,1.3,.65)
 elif ref=='L3':size=(4.3,4.3,2.1)
 elif ref=='S1':
  # Combined body+actuator box from actual F.Fab, used conservatively.
  pts=[]
  for g in f:
   if not isinstance(g,list)or not g or not str(g[0]).startswith('fp_'):continue
   lay=child(g,'layer')
   if not lay or lay[1]not in ['F.Fab','B.Fab']:continue
   for key in ['start','end','center']:
    q=child(g,key)
    if q:pts.append(tuple(map(float,q[1:3])))
   if g[0]=='fp_poly':pts += [tuple(map(float,q[1:3]))for q in child(g,'pts')[1:]]
  a=math.radians(rot);p=[(x+lx*math.cos(a)+ly*math.sin(a),y-lx*math.sin(a)+ly*math.cos(a))for lx,ly in pts]
  lo=[min(q[0]for q in p),min(q[1]for q in p),-.5];hi=[max(q[0]for q in p),max(q[1]for q in p),1.5]
  components.append(dict(ref=str(ref),min=lo,max=hi,side='front',model='PCM12.step; actual solid controls cup clearance, box combines noncoincident features'));continue
 elif '0402'in fp:size=(1.2,.7,.8)
 elif '0603'in fp:size=(1.8,1,1.0)
 else:raise ValueError((ref,fp))
 a=math.radians(rot);w=abs(size[0]*math.cos(a))+abs(size[1]*math.sin(a));h=abs(size[0]*math.sin(a))+abs(size[1]*math.cos(a));back=side=='B.Cu';zmin=-1.6-size[2]if back else 0;zmax=-1.6 if back else size[2]
 if ref=='LS1':zmin,zmax=3.65,8.25
 lo=[round(x-w/2,4),round(y-h/2,4),round(zmin,4)];hi=[round(x+w/2,4),round(y+h/2,4),round(zmax,4)]
 components.append(dict(ref=str(ref),min=lo,max=hi,side='back'if back else'front',footprint=str(fp)))
 if not back and ref!='LS1':
  dx=max(lo[0]-15,0,15-hi[0]);dy=max(lo[1]-29,0,29-hi[1]);r=math.hypot(dx,dy)
  if r<11.2:baffle.append(dict(ref=str(ref),nearest_mm=r))
report=dict(board=str(path),board_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),board_mm=[33,40,1.6],front_z=0,back_z=-1.6,speaker_center=[15,29],speaker_nominal_rear_z=3.85,speaker_front_z=8.25,baffle_keepout=dict(center=[15,29],diameter_mm=22.4,allow_masked_copper=True,allow_open_holes=False),antenna_exclusion=dict(min=[0,0],max=[33,4.8],all_layers=True),components=components,probes=probes,front_body_baffle_conflicts=baffle,notes=['S1 is independently checked with the actual STEP solid; its aggregate box is conservative.','LS1 is case-mounted/hand-wired, not an SMT body at board Z0.','BT1 envelope includes the20mm cell; use the actual holder STEP for insertion/latch details.','Package boxes include conservative tolerances; footprints/courtyards are not modeled as solid bodies.'])
assert not baffle,baffle
(root/'review/mechanical-placements.json').write_text(json.dumps(report,indent=2)+'\n');print('Mechanical map:',len(components),'bodies,',len(probes),'probes; front bodies clear baffle circle')
