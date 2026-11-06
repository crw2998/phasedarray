#!/usr/bin/env python3
"""Add a validated via/fanout outside component paste lands. Bare test-pad vias are allowed."""
from pathlib import Path
import json,subprocess,math,sys
from guarded_copper import add,p,exe,parse,child,children

def run(args):
 r=subprocess.run([exe,*args,'--board',str(p),'--json'],capture_output=True,text=True)
 try:d=json.loads(r.stdout)
 except:raise RuntimeError(r.stderr+r.stdout)
 return r.returncode,d

def do(ref,prefer=None,width=.15):
 rc,d=run(['locate','--ref',ref]);assert not rc,d
 x,y=d['x'],d['y'];net=d['net'];layer=d['layer']
 # Exact paste rectangles, not courtyard/body boxes. All physical land sizes/angles come from the CAD engine.
 _,sc=run(['locate','--region','0,0,33,48','--limit','2000']);rects=[]
 ast=parse(p.read_text());paste_ids=set()
 for f in children(ast,'footprint'):
  rf=str(next(q[2]for q in children(f,'property')if q[1]=='Reference'))
  for q in children(f,'pad'):
   if any('Paste'in str(z)for z in child(q,'layers')[1:]):paste_ids.add(rf+'.'+str(q[1]))
 for v in sc.get('items',[]):
  if v.get('kind')!='pad' or v.get('ref','').split('#')[0]not in paste_ids:continue
  a,b,c,d=v['bbox_mm'];rects.append((a-.35,b-.35,c+.35,d+.35))
 def pastes(q):return any(a<q[0]<c and b<q[1]<d for a,b,c,d in rects)
 tried=0
 def attempt(q):
  nonlocal tried
  if q is None or pastes(q):return None
  tried+=1
  rc,vd=run(['via','--net',net,'--at',f'{q[0]},{q[1]}','--via-size','.6','--via-drill','.3'])
  if rc:return None
  if ref.startswith('TP') and math.dist(q,(x,y))<.7:return dict(ref=ref,net=net,xy=[x,y],via=list(q),layer=layer,track=False)
  dx=q[0]-x;dy=q[1]-y;m=min(abs(dx),abs(dy));mid=(x+math.copysign(m,dx),y+math.copysign(m,dy));pts=[(x,y)]
  if math.dist(mid,pts[-1])>.001:pts.append(mid)
  if math.dist(q,pts[-1])>.001:pts.append(q)
  gd=add(net,layer,width,pts)
  if gd['kept']:return dict(ref=ref,net=net,xy=[x,y],via=list(q),layer=layer,track=True)
  run(['via','--remove','--net',net,'--at',f'{q[0]},{q[1]}'])
  return None
 # Try the intentional landing first; a fine exhaustive legality grid is costly.
 early=([prefer] if prefer else [])+([(x,y)] if ref.startswith('TP') else [])
 for q in early:
  d=attempt(q)
  if d:return d
 x0=max(.4,x-2);x1=min(32.6,x+2);y0=max(.4,y-2);y1=min(47.6,y+2)
 _,grid=run(['locate','--region',f'{x0},{y0},{x1},{y1}','--grid','.25','--net',net]);o=grid['origin_cell_centre'];ps=[]
 for j,row in enumerate(grid['grid']):
  for i,c in enumerate(row):
   if c in '.o':ps.append((round(o[0]+i*.25,6),round(o[1]+j*.25,6)))
 ps.sort(key=lambda q:math.dist(q,(x,y)))
 for q in ps:
  if tried>=12:break
  d=attempt(q)
  if d:return d
 return dict(ref=ref,net=net,failed=True,tried=tried)
if __name__=='__main__':
 pref=tuple(map(float,sys.argv[2].split(',')))if len(sys.argv)>2 else None
 print(json.dumps(do(sys.argv[1],pref,float(sys.argv[3])if len(sys.argv)>3 else.15),indent=2))
