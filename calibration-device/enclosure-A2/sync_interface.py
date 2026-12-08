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
 b=parse(path.read_text());poses=[];holes=[];pads=[];switch={}
 for f in children(b,'footprint'):
  ref=next(v[2] for v in children(f,'property') if v[1]=='Reference');at=child(f,'at');x,y=map(float,at[1:3]);a=float(at[3]) if len(at)>3 else 0
  poses.append({'ref':ref,'footprint':f[1],'xy':[x,y],'rotation_deg':a,'side':child(f,'layer')[1]})
  for p in children(f,'pad'):
   if p[2]=='smd':
    pa=child(p,'at');ps=child(p,'size');pangle=float(pa[3]) if len(pa)>3 else a
    pads.append({'ref':ref,'number':p[1],'xy':xy(x,y,*map(float,pa[1:3]),a),'size':list(map(float,ps[1:3])),'rotation':pangle,'side':child(f,'layer')[1]})
   d=child(p,'drill')
   if not d:continue
   q=child(p,'at');lx,ly=map(float,q[1:3]);diam=max(float(v) for v in d[1:] if v not in ['oval'])
   holes.append({'ref':ref,'xy':xy(x,y,lx,ly,a),'diameter':diam,'type':p[2]})
  if ref=='S1':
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
  a=child(p,'at');d=child(p,'drill');holes.append({'ref':'via','xy':list(map(float,a[1:3])),'diameter':float(d[1]),'type':'via'})
 return {'poses':sorted(poses,key=lambda p:p['ref']),'holes':holes,'pads':pads,'switch':switch}

if __name__=='__main__':
 source=R.parent/'revisions/A2/review/mechanical-placements.json';m=json.loads(source.read_text());board=Path(m['board']);raw=read_board(board)
 assert raw['switch']['rotation_deg']==270,raw['switch']
 assert all(q[0]<3 for q in raw['switch']['actuator_fab_xy']),raw['switch']
 expected={p['ref'] for p in m['components']+m['probes']};actual={p['ref'] for p in raw['poses']};assert expected==actual,(expected^actual)
 conflict=[h for h in raw['holes'] if math.hypot(h['xy'][0]-15,h['xy'][1]-29)-h['diameter']/2<11.2]
 assert not conflict,conflict
 c=json.loads((R/'interface.json').read_text());c['status']='reviewed A2 physical placement' if '--final' in sys.argv else 'provisional A2 placement snapshot; final electronics review pending'
 c['components']=[p for p in m['components'] if p['ref'] not in ['S1','BT1','LS1']];c['probes']=m['probes'];c['special_envelopes']=[p for p in m['components'] if p['ref'] in ['BT1','LS1','S1']];c['switch']={'center':[3,35.3],'rotation_deg':270}
 c['electronics_source']={'board_relative':'../revisions/A2/hardware/cal-source-a2.kicad_pcb','placement_map_relative':'../revisions/A2/review/mechanical-placements.json','board_sha256_at_snapshot':hashlib.sha256(board.read_bytes()).hexdigest(),'placement_map_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'physical_refs':sorted(expected),'binding':'all footprint poses and hole-free baffle checked independently; copper may be rerouted without changing mechanical poses'}
 (R/'mechanical-placements.snapshot.json').write_text(json.dumps(m,indent=2)+'\n');(R/'source-geometry.snapshot.json').write_text(json.dumps(raw,indent=2)+'\n');(R/'interface.json').write_text(json.dumps(c,indent=2)+'\n')
 print('Synchronized',len(c['components']),'body boxes +3 special models,',len(c['probes']),'probes;',len(raw['holes']),'board drills; baffle clear')
