#!/usr/bin/env python3
"""Plan a simple inner-layer via-to-via path; final authority is kicad-rs DRC.
Ignores pours (refilled afterward), respects all vias, inner tracks and board edge.
Only use between already validated via endpoints. No pad/fanout routing is inferred.
"""
import heapq,math,subprocess,sys
from pathlib import Path
from sexpr import parse,child,children
root=Path(__file__).resolve().parents[1];net,layer,start,end=sys.argv[1:5];start=tuple(map(float,start.split(',')));end=tuple(map(float,end.split(',')));width=float(sys.argv[5]) if len(sys.argv)>5 else .15;clearance=.15;pitch=.1
b=parse((root/'hardware/cal-source-a2.kicad_pcb').read_text());disks=[];lines=[];rects=[]
for v in children(b,'via'):
 if child(v,'net')[-1]!=net:
  p=child(v,'at');size=child(v,'size');disks.append((float(p[1]),float(p[2]),float(size[1])/2+width/2+clearance+.035))
for v in children(b,'segment'):
 if child(v,'layer')[1]==layer and child(v,'net')[-1]!=net:
  a=child(v,'start');z=child(v,'end');lines.append((float(a[1]),float(a[2]),float(z[1]),float(z[2]),float(child(v,'width')[1])/2+width/2+clearance+.035))
if True:
 import json
 scene=json.loads(subprocess.check_output(['/root/workspace/kicad-rs-target/debug/pcbr','locate','--board',str(root/'hardware/cal-source-a2.kicad_pcb'),'--region','0,0,33,40','--limit','2000','--json']))
 for item in scene['items']:
  if item['kind']=='pad' and layer in item['layers'] and item['net']!=net:
   x,y=item['at'];w,h=item['size_mm'];rot=math.radians(item.get('rotation',0));w,h=abs(w*math.cos(rot))+abs(h*math.sin(rot)),abs(w*math.sin(rot))+abs(h*math.cos(rot));margin=width/2+(.25 if item['net']=='' and len(item['layers'])>2 else clearance)+.025
   rects.append((x-w/2-margin,y-h/2-margin,x+w/2+margin,y+h/2+margin))
def segdist(x,y,a,c,z,w):
 dx,dy=z-a,w-c;u=max(0,min(1,((x-a)*dx+(y-c)*dy)/(dx*dx+dy*dy))) if dx*dx+dy*dy else 0
 return math.hypot(x-a-u*dx,y-c-u*dy)
def grid(p):return tuple(round(v/pitch) for v in p)
s,g=grid(start),grid(end);lo=(max(7,min(s[0],g[0])-35),max(7,min(s[1],g[1])-35));hi=(min(323,max(s[0],g[0])+35),min(393,max(s[1],g[1])+35));cache={}
def blocked(p):
 if p in cache:return cache[p]
 x,y=p[0]*pitch,p[1]*pitch
 bad=p[0]<lo[0] or p[0]>hi[0] or p[1]<lo[1] or p[1]>hi[1]
 if not bad:bad=any((x-a)**2+(y-c)**2<r*r for a,c,r in disks)
 if not bad:bad=any(segdist(x,y,a,c,z,w)<r for a,c,z,w,r in lines)
 if not bad:bad=any(a<=x<=z and c<=y<=w for a,c,z,w in rects)
 cache[p]=bad;return bad
assert not blocked(s) and not blocked(g),'endpoint blocked'
front=[(0,s)];cost={s:0};prev={};moves=[(a,z)for a in[-1,0,1]for z in[-1,0,1]if a or z]
while front:
 _,p=heapq.heappop(front)
 if p==g:break
 for dx,dy in moves:
  q=p[0]+dx,p[1]+dy
  if blocked(q) or (dx and dy and (blocked((p[0]+dx,p[1])) or blocked((p[0],p[1]+dy)))):continue
  v=cost[p]+math.hypot(dx,dy)
  if v<cost.get(q,1e30):cost[q]=v;prev[q]=p;heapq.heappush(front,(v+math.hypot(q[0]-g[0],q[1]-g[1]),q))
else:raise SystemExit('no inner-layer corridor')
path=[g]
while path[-1]!=s:path.append(prev[path[-1]])
path.reverse();pts=[path[0]]
for a,p,z in zip(path,path[1:],path[2:]):
 if (p[0]-a[0],p[1]-a[1])!=(z[0]-p[0],z[1]-p[1]):pts.append(p)
pts.append(g);points=';'.join(f'{x*pitch:.3f},{y*pitch:.3f}'for x,y in pts)
print(points,flush=True)
subprocess.run([sys.executable,str(root/'generator/manual_copper.py'),net,layer,str(width),points],check=True)
