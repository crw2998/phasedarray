#!/usr/bin/env python3
"""Connect SMT supply pads to ordinary nearby plane vias, using kicad-rs legality maps.
Avoids via-in-pad: a candidate must clear the pad aperture by >=0.20mm.
Every surface path is independently accepted by kicad-rs conflicts before retention.
"""
import json,math,subprocess,sys
from pathlib import Path
from sexpr import parse,child,children
root=Path(__file__).resolve().parents[1];board=root/'hardware/cal-source-a2.kicad_pcb';exe='/root/workspace/kicad-rs-target/debug/pcbr';net=sys.argv[1]
def command(*args):
 r=subprocess.run([exe,*args,'--board',str(board),'--json'],capture_output=True,text=True)
 try:return r,json.loads(r.stdout)
 except:return r,{}
_,scene=command('locate','--region','0,0,33,40','--limit','2000')
pads=[p for p in scene['items'] if p['kind']=='pad' and p['net']==net and any(l in p['layers']for l in ['F.Cu','B.Cu'])]
if len(sys.argv)>2:pads=[p for p in pads if p['ref'] in sys.argv[2:]]
pads.sort(key=lambda p:(not p['ref'].startswith('U'),p['ref']))
results=[]
def existing():
 b=parse(board.read_text());return [tuple(map(float,child(v,'at')[1:3])) for v in children(b,'via') if child(v,'net')[-1]==net]
def outside(p,q):
 x,y=p['at'];w,h=p['size_mm'];ang=math.radians(p.get('rotation',0));ww=abs(w*math.cos(ang))+abs(h*math.sin(ang));hh=abs(w*math.sin(ang))+abs(h*math.cos(ang))
 return not(x-ww/2-.5<q[0]<x+ww/2+.5 and y-hh/2-.5<q[1]<y+hh/2+.5)
for p in pads:
 x,y=p['at'];layer='F.Cu' if 'F.Cu'in p['layers']else'B.Cu';ex=existing();candidates=sorted([q for q in ex if math.dist((x,y),q)<4],key=lambda q:math.dist((x,y),q))
 _,grid=command('locate','--region',f'{max(.6,x-3)},{max(.6,y-3)},{min(32.4,x+3)},{min(39.4,y+3)}','--grid','0.2','--net',net)
 free=[]
 for row in grid.get('grid_rows',[]):
  for xx,c in zip(grid['col_x_mm'],row['cells']):
   q=(xx,row['y_mm'])
   if c in '.o' and all(outside(pp,q)for pp in pads):free.append(q)
 free.sort(key=lambda q:math.dist((x,y),q));candidates += [q for q in free if q not in candidates][:15]
 ok=False;attempts=[]
 for q in candidates[:20]:
  fresh=q not in ex
  if fresh:
   vr,vj=command('via','--at',f'{q[0]},{q[1]}','--net',net)
   if vr.returncode:continue
  r=subprocess.run([sys.executable,str(root/'generator/route_inner.py'),net,layer,f'{x},{y}',f'{q[0]},{q[1]}'],capture_output=True,text=True)
  attempts.append(dict(via=q,result=r.returncode,detail=r.stdout[-500:] if r.returncode else r.stdout))
  if r.returncode==0:ok=True;break
  if fresh:command('via','--at',f'{q[0]},{q[1]}','--net',net,'--remove')
 results.append(dict(pad=p['ref'],at=p['at'],connected=ok,attempts=attempts))
 print(p['ref'], 'connected'if ok else'NEEDS_REVIEW',flush=True)
(root/f'review/stitch-{net}.json').write_text(json.dumps(results,indent=2)+'\n')
