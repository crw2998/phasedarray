#!/usr/bin/env python3
"""Freeze the settled electronics placement into the enclosure's reproducible interface."""
from pathlib import Path
import hashlib,json,re,math,sys
R=Path(__file__).resolve().parent

def parse(text):
 stack=[];root=None
 for t in re.findall(r'"(?:\\.|[^"\\])*"|[()]|[^\s()]+',text):
  if t=='(':
   p=[]
   if stack:stack[-1].append(p)
   stack.append(p)
  elif t==')':
   p=stack.pop()
   if not stack:root=p
  else:stack[-1].append(json.loads(t) if t.startswith('"') else t)
 return root

def child(p,n):return next((v for v in p if isinstance(v,list) and v and v[0]==n),None)
def children(p,n):return [v for v in p if isinstance(v,list) and v and v[0]==n]
def xy(x,y,lx,ly,angle):
 a=math.radians(angle);return [x+lx*math.cos(a)+ly*math.sin(a),y-lx*math.sin(a)+ly*math.cos(a)]
def read_board(path):
 b=parse(path.read_text());poses=[];holes=[];pads=[];switch={};fab_rectangles=[]
 for f in children(b,'footprint'):
  ref=next(v[2] for v in children(f,'property') if v[1]=='Reference');at=child(f,'at');x,y=map(float,at[1:3]);a=float(at[3]) if len(at)>3 else 0
  poses.append({'ref':ref,'footprint':f[1],'xy':[x,y],'rotation_deg':a,'side':child(f,'layer')[1]})
  for p in children(f,'pad'):
   if p[2]in ['smd','thru_hole']:
    pa=child(p,'at');ps=child(p,'size');pangle=float(pa[3]) if len(pa)>3 else a
    pads.append({'ref':ref,'number':p[1],'xy':xy(x,y,*map(float,pa[1:3]),a),'size':list(map(float,ps[1:3])),'rotation':pangle,'side':child(f,'layer')[1],'pad_type':p[2]})
   d=child(p,'drill')
   if not d:continue
   q=child(p,'at');lx,ly=map(float,q[1:3]);ds=[float(v)for v in d[1:]if v!='oval'];diam=max(ds);da=float(q[3])if len(q)>3 else a
   holes.append({'ref':ref,'xy':xy(x,y,lx,ly,a),'diameter':diam,'drill_shape':'oval'if 'oval'in d else'circle','drill_size_mm':ds if len(ds)==2 else[ds[0],ds[0]],'rotation_deg':da,'type':p[2]})
  if ref=='S1':
   for g in children(f,'fp_rect'):
    la=child(g,'layer')
    if la and la[1]in ['F.Fab','B.Fab']:
     aa=child(g,'start');bb=child(g,'end');pts=[xy(x,y,lx,ly,a)for lx in [float(aa[1]),float(bb[1])]for ly in [float(aa[2]),float(bb[2])]]
     fab_rectangles.append({'ref':ref,'min':[min(z[0]for z in pts),min(z[1]for z in pts)],'max':[max(z[0]for z in pts),max(z[1]for z in pts)]})
   tips=[]
   for g in f:
    if not isinstance(g,list) or not g or not str(g[0]).startswith('fp_'):continue
    layer=child(g,'layer')
    if not layer or layer[1]!='F.Fab':continue
    q=[]
    for key in ['start','end']:
     v=child(g,key)
     if v:q.append(v[1:3])
    if g[0]=='fp_poly':q += [v[1:3] for v in child(g,'pts')[1:]]
    for qx,qy in q:
     if float(qy)>1.7:tips.append(xy(x,y,float(qx),float(qy),a))
   switch={'center':[x,y],'rotation_deg':a,'actuator_fab_xy':tips,'guide_holes':[h for h in holes if h['ref']=='S1']}
 for p in children(b,'via'):
  a=child(p,'at');d=child(p,'drill');holes.append({'ref':'via','xy':list(map(float,a[1:3])),'diameter':float(d[1]),'drill_shape':'circle','drill_size_mm':[float(d[1]),float(d[1])],'rotation_deg':0,'type':'via'})
 return {'poses':sorted(poses,key=lambda p:p['ref']),'holes':holes,'pads':pads,'switch':switch,'fab_rectangles':fab_rectangles}

if __name__=='__main__':
 import argparse
 ap=argparse.ArgumentParser();ap.add_argument('--map',type=Path,default=R.parent/'revisions/A4/review/mechanical-placements.json');ap.add_argument('--board',type=Path,default=R.parent/'revisions/A4/hardware/cal-source-a4.kicad_pcb');ap.add_argument('--final',action='store_true');a=ap.parse_args()
 m=json.loads(a.map.read_text());raw=read_board(a.board);c=json.loads((R/'interface.json').read_text())
 assert sorted(m['footprint_poses'],key=lambda p:p['ref'])==raw['poses'],'Mechanical map poses differ from actual PCB'
 if a.final:
  assert m['board_sha256']==hashlib.sha256(a.board.read_bytes()).hexdigest(),'Mechanical map is stale for the final canonical PCB; regenerate it after final board edits'
 assert len(raw['poses'])>20,'empty board is not an interface'
 assert all(p['side']=='B.Cu' or p['ref'].startswith('TP')for p in raw['poses']),raw['poses']
 # The two case-mounted parts have a PCB solder-land symbol, not a body on the board.
 external=['LS1','J3'];c['external_refs']=external
 c['components']=[p for p in m['components']if p['ref']not in external];c['probes']=m['probes']
 # The switch's aggregate bounding box includes empty space beside its narrow actuator.
 # Build the two actual F.Fab rectangles with the same0.15mm XY body tolerance instead.
 for p in c['components']:
  if p['ref']=='S1':
   rs=[v for v in raw['fab_rectangles']if v['ref']=='S1'];assert len(rs)==2,rs
   p['sub_envelopes']=[{'min':[v['min'][0]-.15,v['min'][1]-.15,p['min'][2]],'max':[v['max'][0]+.15,v['max'][1]+.15,p['max'][2]]}for v in rs]
   p['model_note']='Two actual source F.Fab rectangles, each expanded0.15mm; aggregate box is not a filled solid.'
  p['color']=[.65,.67,.70]if p['ref']in ['U1','J1']else[.87,.86,.81]if p['ref']=='J2'else[.12,.63,.22]if p['ref']=='D2'else[.23,.24,.25]
 # C1 is the taller/wider4.7uF0402 variant, not the generic1.1x.6x.6 body.
 # Its Samsung primary maximum applies to all three dimensions.
 c1=next(p for p in c['components']if p['ref']=='C1');bb=c1['local_top_view_body']
 assert bb[2]-bb[0]>=1.2-1e-8 and bb[3]-bb[1]>=.7-1e-8 and bb[4]>=.7-1e-8,'C1 body map must cover primary max1.20x0.70x0.70mm'
 # Bind access holes directly to the placement, rather than maintaining copied coordinates.
 poses={p['ref']:p for p in raw['poses']};uy=poses['J1']['xy'][1]
 usb_fp=poses['J1']['footprint'];assert poses['J1']['side']=='B.Cu'and poses['J1']['rotation_deg']==270,'Case requires the USB mouth toward+X'
 if 'HRO_TYPE-C-31-M-12'in usb_fp:
  usb_mpn='HRO TYPE-C-31-M-12';mouth=poses['J1']['xy'][0]+3.65
  usb_note='HRO primary drawing and actual PCB pose; shell slots checked on both board faces; physical cable fit remains'
 elif 'USB4110'in usb_fp:
  usb_mpn='GCT USB4110';mouth=poses['J1']['xy'][0]+3.675;usb_note='Provisional pre-ECO GCT checkpoint; HRO replacement pending'
 else:raise AssertionError('Unsupported USB physical interface: '+usb_fp)
 c['ports']['usb'].update(opening_min=[c['pcb']['width']-.5,uy-6.5,-7.2],opening_max=[c['case']['xmax']+.5,uy+6.5,1.05],mpn=usb_mpn,mouth_center=[mouth,uy,-c['pcb']['thickness']-1.63],body_height_max=3.36,status=usb_note)
 c['ports']['rear_tools']=[{'ref':ref,'function':fun,'xy':poses[ref]['xy'],'diameter':3.2}for ref,fun in [('S2','RESET'),('S3','BOOT')]]
 c['ports']['rear_views']=[{'ref':'D2','function':'status LED','xy':poses['D2']['xy'],'diameter':3.0}]
 c['ports']['power']['status']='actual source F.Fab actuator points+X; tool slot checked against compound body'

 expected={p['ref']for p in c['components']+c['probes']}|set(external);actual={p['ref']for p in raw['poses']}
 assert expected==actual,(sorted(expected-actual),sorted(actual-expected))
 for p in c['components']:
  assert len(p['min'])==len(p['max'])==3 and all(bb>aa for aa,bb in zip(p['min'],p['max'])),p
 c['electronics_source']={'bound':a.final,'board_relative':'../revisions/A4/hardware/cal-source-a4.kicad_pcb','placement_map_relative':'../revisions/A4/review/mechanical-placements.json','board_sha256_at_snapshot':hashlib.sha256(a.board.read_bytes()).hexdigest(),'placement_map_sha256':hashlib.sha256(a.map.read_bytes()).hexdigest(),'physical_refs':sorted(actual),'binding':'The live PCB hash plus every footprint pose, pad and drill must match this snapshot.'}
 c['status']='final A4 PCB placement bound; physical print and battery sample fit remain'if a.final else'provisional A4 placement snapshot; final review pending'
 (R/'mechanical-placements.snapshot.json').write_text(json.dumps(m,indent=2)+'\n');(R/'source-geometry.snapshot.json').write_text(json.dumps(raw,indent=2)+'\n');(R/'interface.json').write_text(json.dumps(c,indent=2)+'\n')
 import csv
 out=R/'output';out.mkdir(exist_ok=True)
 with(out/'probe-access.csv').open('w',newline='')as h:
  w=csv.writer(h);w.writerow(['reference','net','x_mm','y_mm','side','access'])
  for p in c['probes']:w.writerow([p['ref'],p['net'],*p['xy'],p.get('side','front'),'remove front cover/cap/speaker assembly; front-side pad exposed; battery may remain fitted'])
 print('Bound',len(raw['poses']),'footprints,',len(raw['holes']),'drills,',len(c['components']),'body envelopes')
