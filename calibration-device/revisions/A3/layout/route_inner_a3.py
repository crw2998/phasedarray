#!/usr/bin/env python3
"""Simple guarded inner-layer via-to-via routing. Existing planes are refilled afterward."""
from pathlib import Path
import sys,heapq,math,json,subprocess
from guarded_copper import add,p,exe,parse,child,children
net,layer,start,end=sys.argv[1:5];start=tuple(map(float,start.split(',')));end=tuple(map(float,end.split(',')));width=float(sys.argv[5])if len(sys.argv)>5 else.15;pitch=.1;clearance=.15
b=parse(p.read_text());disks=[];lines=[];rects=[];polys=[]
for v in children(b,'via'):
 if child(v,'net')[-1]!=net:
  a=child(v,'at');disks.append((float(a[1]),float(a[2]),float(child(v,'size')[1])/2+width/2+clearance+.025))
for v in children(b,'segment'):
 if child(v,'layer')[1]==layer and child(v,'net')[-1]!=net:
  a=child(v,'start');z=child(v,'end');lines.append((float(a[1]),float(a[2]),float(z[1]),float(z[2]),float(child(v,'width')[1])/2+width/2+clearance+.025))
scene=json.loads(subprocess.check_output([exe,'locate','--board',str(p),'--region','0,0,33,48','--limit','2000','--json']))
for v in scene['items']:
 if v['kind']=='pad'and layer in v['layers']and v['net']!=net:
  a,c,z,w=v['bbox_mm'];m=width/2+(.2 if v['net']==''else clearance)+.025;rects.append((a-m,c-m,z+m,w+m))
for z in children(b,'zone'):
 ko=child(z,'keepout');ls=child(z,'layers')or child(z,'layer')
 if not ko or layer not in ls[1:]:continue
 tr=child(ko,'tracks')
 if tr and tr[1]=='not_allowed':polys.append([tuple(map(float,q[1:3]))for q in child(child(z,'polygon'),'pts')[1:]])
def sd(x,y,a,c,z,w):
 dx=z-a;dy=w-c;l=dx*dx+dy*dy;u=max(0,min(1,((x-a)*dx+(y-c)*dy)/l))if l else 0;return math.hypot(x-a-u*dx,y-c-u*dy)
def pointpoly(x,y,pts):
 inside=False
 for(a,b),(c,d)in zip(pts,pts[1:]+pts[:1]):
  if(b>y)!=(d>y)and x<(c-a)*(y-b)/(d-b)+a:inside=not inside
 return inside
s=tuple(round(v/pitch)for v in start);g=tuple(round(v/pitch)for v in end);margin=.25+width/2+.035;lo=(max(math.ceil(margin/pitch),min(s[0],g[0])-400),max(math.ceil(margin/pitch),min(s[1],g[1])-500));hi=(min(math.floor((33-margin)/pitch),max(s[0],g[0])+400),min(math.floor((48-margin)/pitch),max(s[1],g[1])+500));cache={}
def blocked(q):
 if q in cache:return cache[q]
 x,y=q[0]*pitch,q[1]*pitch;bad=q[0]<lo[0]or q[0]>hi[0]or q[1]<lo[1]or q[1]>hi[1]
 if not bad:bad=any((x-a)**2+(y-c)**2<r*r for a,c,r in disks)
 if not bad:bad=any(sd(x,y,a,c,z,w)<r for a,c,z,w,r in lines)
 if not bad:bad=any(a<=x<=z and c<=y<=w for a,c,z,w in rects)
 if not bad:
  for pts in polys:
   if pointpoly(x,y,pts)or any(sd(x,y,*a,*z)<width/2+.025 for a,z in zip(pts,pts[1:]+pts[:1])):bad=True;break
 cache[q]=bad;return bad
def reasons(q):
 x,y=q[0]*pitch,q[1]*pitch
 return dict(disks=[v for v in disks if math.hypot(x-v[0],y-v[1])<v[2]], lines=[v for v in lines if sd(x,y,*v[:4])<v[4]], rects=[v for v in rects if v[0]<=x<=v[2] and v[1]<=y<=v[3]], polygons=[v for v in polys if pointpoly(x,y,v)])
assert not blocked(s),f'start blocked {start}: {reasons(s)}'
assert not blocked(g),f'end blocked {end}: {reasons(g)}' 
fr=[(0,s)];cost={s:0};prev={};moves=[(a,z)for a in[-1,0,1]for z in[-1,0,1]if a or z]
while fr:
 _,q=heapq.heappop(fr)
 if q==g:break
 for dx,dy in moves:
  t=(q[0]+dx,q[1]+dy)
  if blocked(t)or(dx and dy and(blocked((q[0]+dx,q[1]))or blocked((q[0],q[1]+dy)))):continue
  v=cost[q]+math.hypot(dx,dy)
  if v<cost.get(t,1e99):cost[t]=v;prev[t]=q;heapq.heappush(fr,(v+math.hypot(t[0]-g[0],t[1]-g[1]),t))
else:raise SystemExit('noinnercorridor')
path=[g]
while path[-1]!=s:path.append(prev[path[-1]])
path.reverse();pts=[path[0]]
for a,q,z in zip(path,path[1:],path[2:]):
 if(q[0]-a[0],q[1]-a[1])!=(z[0]-q[0],z[1]-q[1]):pts.append(q)
pts.append(g);coords=[(x*pitch,y*pitch)for x,y in pts]
if math.dist(start,coords[0])>.0001:coords=[start]+coords
if math.dist(end,coords[-1])>.0001:coords.append(end)
# Replace grid staircases by the furthest visible 45-degree corner pair.
# The final native/Rust geometry guard remains authoritative.
def clear_segment(a,b):
 length=math.dist(a,b)
 for i in range(max(1,math.ceil(length/.025))+1):
  t=i/max(1,math.ceil(length/.025));x=a[0]+(b[0]-a[0])*t;y=a[1]+(b[1]-a[1])*t
  if any(math.hypot(x-c,y-d)<r for c,d,r in disks):return False
  if any(sd(x,y,*v[:4])<v[4] for v in lines):return False
  if any(c<=x<=e and d<=y<=f for c,d,e,f in rects):return False
  for ps in polys:
   if pointpoly(x,y,ps) or any(sd(x,y,*c,*d)<width/2+.025 for c,d in zip(ps,ps[1:]+ps[:1])):return False
 return True
def bends(a,b):
 dx=b[0]-a[0];dy=b[1]-a[1];m=min(abs(dx),abs(dy));sx=math.copysign(1,dx);sy=math.copysign(1,dy)
 if abs(dx)<1e-7 or abs(dy)<1e-7 or abs(abs(dx)-abs(dy))<1e-7:return [[a,b]]
 return [[a,(a[0]+sx*m,a[1]+sy*m),b],[a,(b[0]-sx*m,b[1]-sy*m),b]]
smooth=[coords[0]];i=0
while i<len(coords)-1:
 for k in range(len(coords)-1,i,-1):
  candidates=bends(coords[i],coords[k]);ok=next((q for q in candidates if all(clear_segment(a,b) for a,b in zip(q,q[1:]))),None)
  if ok:
   smooth.extend(ok[1:]);i=k;break
 else:
  smooth.append(coords[i+1]);i+=1
coords=smooth
d=add(net,layer,width,coords);print(json.dumps(dict(net=net,layer=layer,width=width,points=coords,**d)),flush=True)
if not d['kept']:raise SystemExit(1)
