#!/usr/bin/env python3
"""Read the persisted PCB; export body bounds, actual poses, pads and drills."""
from pathlib import Path
import os,sys,math,json,hashlib
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'generator'))
from sexpr import *
p=Path(os.environ.get('A4_BOARD',str(root/'hardware/cal-source-a4.kicad_pcb')));b=parse(p.read_text())
poses=[];components=[];probes=[];drills=[];pads=[]
netlist=parse((root/'hardware/cal-source-a4.net').read_text())
partcodes={str(child(c,'ref')[1]):str(next((v[2]for v in children(child(c,'fields'),'field')if child(v,'name')[1]=='LCSC'),'') )for c in children(child(netlist,'components'),'comp')}
# Source/component TOP-VIEW local body bounds; bottom placement includes true reflection.
fixed={
'U1':(-6.75,-8.45,6.75,8.45,2.55),
'J1':(-4.7,-3.9,4.7,3.9,3.36),
'J2':(-4.05,-3.3,4.05,4.5,5.7),
'S1':(-3.45,-1.525,3.45,4.025,1.6),
'S2':(-2.6,-2.6,2.6,2.6,1.55),'S3':(-2.6,-2.6,2.6,2.6,1.55),
'U2':(-1.6,-1.6,1.6,1.6,1.0),'U3':(-.85,-1.05,.85,1.05,.6),
'U4':(-1.55,-1.55,1.55,1.55,.8),'U6':(-.9,-1.55,.9,1.55,1.2),'U7':(-.9,-1.55,.9,1.55,1.45),
'L1':(-1.35,-1.1,1.35,1.1,1.2),
'D1':(-.9,-1.55,.9,1.55,1.45),'D2':(-.85,-.45,.85,.45,.5),
'J3':(-2.1,-.9,2.1,.9,1.5),
}
def trans(x,y,a,back,lx,ly):
 c=math.cos(math.radians(a));s=math.sin(math.radians(a))
 return (x+lx*c+(-ly if back else ly)*s,y-lx*s+(-ly if back else ly)*c)
for f in children(b,'footprint'):
 ref=str(next(v[2]for v in children(f,'property')if v[1]=='Reference'));at=child(f,'at');x,y=map(float,at[1:3]);a=float(at[3])if len(at)>3 else 0;back=child(f,'layer')[1]=='B.Cu'
 poses.append(dict(ref=ref,xy=[x,y],rotation_deg=a,side='B.Cu'if back else'F.Cu',footprint=str(f[1])))
 for q in children(f,'pad'):
  pa=child(q,'at');lx,ly=map(float,pa[1:3]);# pad local coordinates already reflected by KiCad; rotation applies directly.
  c=math.cos(math.radians(a));s=math.sin(math.radians(a));gx=x+lx*c+ly*s;gy=y-lx*s+ly*c
  n=child(q,'net');dr=child(q,'drill');pads.append(dict(ref=ref,pin=str(q[1]),xy=[round(gx,6),round(gy,6)],net=str(n[-1])if n else'',type=str(q[2]),layers=[str(z)for z in child(q,'layers')[1:]]))
  if dr:drills.append(dict(owner=ref,pin=str(q[1]),xy=[round(gx,6),round(gy,6)],drill=[str(z)for z in dr[1:]],type=str(q[2])))
 if ref.startswith('TP'):
  q=children(f,'pad')[0];n=child(q,'net');probes.append(dict(ref=ref,xy=[x,y],diameter_mm=1,side='front',net=str(n[-1])if n else''));continue
 if ref=='LS1':
  components.append(dict(ref=ref,min=[8.9,26.4,3.85],max=[24.1,41.6,8.45],side='external',external_case_mounted=True,footprint=str(f[1]),note='XYcenter16.5,34 fixed; enclosure owns final speakerZ after independent rear cap. Wire pads are actual PCB records.'));continue
 if ref in fixed:box=fixed[ref]
 elif ref.startswith('R'):
  box=(-.55,-.3,.55,.3,.45)if '0402'in f[1]else(-.9,-.5,.9,.5,.8)
 elif ref.startswith('C'):
  if '1206'in f[1]:box=(-1.75,-.95,1.75,.95,1.8)
  elif '0805'in f[1]:box=(-1.075,-.7,1.075,.7,1.4)if ref!='C11'else(-1.15,-.8,1.15,.8,1.6)
  elif '0402'in f[1]:
   code=partcodes[ref]
   if code=='C1525':box=(-.525,-.275,.525,.275,.55)
   elif code=='C318563':box=(-.6,-.35,.6,.35,.7)
   else:box=(-.55,-.3,.55,.3,.6)
  else:box=(-.9,-.5,.9,.5,1.0)
 else:raise ValueError((ref,f[1]))
 xmin,ymin,xmax,ymax,h=box;pts=[trans(x,y,a,back,xx,yy)for xx in[xmin,xmax]for yy in[ymin,ymax]]
 lo=[min(v[0]for v in pts),min(v[1]for v in pts),-1.6-h if back else 0];hi=[max(v[0]for v in pts),max(v[1]for v in pts),-1.6 if back else h]
 components.append(dict(ref=ref,min=[round(v,6)for v in lo],max=[round(v,6)for v in hi],side='back'if back else'front',footprint=str(f[1]),local_top_view_body=list(box)))
for q in children(b,'via'):
 at=child(q,'at');drills.append(dict(owner='via',xy=[float(at[1]),float(at[2])],drill=[str(child(q,'drill')[1])],type='via'))
report=dict(board=str(p),board_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),board_mm=[33,48,1.6],front_z=0,back_z=-1.6,speaker_center=[16.5,34],baffle_keepout=dict(center=[16.5,34],diameter_mm=28,front_components_forbidden=True,open_drills_allowed=True,note='Independent sealed printed rear cap; PCB is not acoustic baffle.'),antenna_exclusion=dict(min=[9.9,-5.4],max=[23.1,0],all_layers=True),housing_metal_clearance_recommendation_mm=15,components=components,probes=probes,footprint_poses=poses,pads=pads,drills=drills,notes=['Bodies include conservative manufacturer tolerances; cavity rules must use worst-case bounds.','Actual board pad local positions already contain the KiCad flip; source body bounds use explicit bottom reflection separately.','Battery/connectors/screws/harness/switching nodes follow the 15 mm radio-metal clearance recommendation. Quiet MCU support components and nearby USB test pads are documented practical exceptions; actual all-layer antenna keepout remains clear.','LS1 is hand-mounted in the case, not atPCBsurface; caseownsZ.','J3 is two hand-wired insulated thermistor leads; external film sensor is bonded to battery.'])
(root/'review').mkdir(exist_ok=True);Path(os.environ.get('A4_MECH_OUTPUT',str(root/'review/mechanical-placements.json'))).write_text(json.dumps(report,indent=2)+'\n');print(len(poses),'poses',len(components),'bodies',len(probes),'probes',len(drills),'drills')
