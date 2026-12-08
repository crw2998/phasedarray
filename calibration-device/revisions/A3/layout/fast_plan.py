import guarded_copper as m
import subprocess,json
m.B=m.p
def cli(*args):
 return json.loads(subprocess.check_output([m.exe,*args,"--board",str(m.p),"--json"],stderr=subprocess.DEVNULL))
m.cli=cli
import numpy as np,math,heapq

def plan(net,layer,start,end,width=.15,goals=None):
 d=m.parse(m.B.read_text()); pitch=.1;clear=.15+width/2+.03
 nx,ny=331,481; mask=np.zeros((nx,ny),dtype=bool)
 mask[:4,:]=True;mask[327:,:]=True;mask[:,:4]=True;mask[:,477:]=True
 def region(x0,y0,x1,y1):
  i0=max(0,math.floor(x0/pitch));j0=max(0,math.floor(y0/pitch));i1=min(nx,math.ceil(x1/pitch)+1);j1=min(ny,math.ceil(y1/pitch)+1)
  return i0,j0,i1,j1,np.arange(i0,i1)[:,None]*pitch,np.arange(j0,j1)[None,:]*pitch
 for v in m.children(d,'via'):
  if m.child(v,'net')[-1]==net:continue
  a,b=map(float,m.child(v,'at')[1:3]);r=float(m.child(v,'size')[1])/2+clear
  i,j,k,l,x,y=region(a-r,b-r,a+r,b+r);mask[i:k,j:l]|=(x-a)**2+(y-b)**2<r*r
 for v in m.children(d,'segment'):
  if m.child(v,'layer')[1]!=layer or m.child(v,'net')[-1]==net:continue
  a,b=map(float,m.child(v,'start')[1:3]);c,e=map(float,m.child(v,'end')[1:3]);r=float(m.child(v,'width')[1])/2+clear
  i,j,k,l,x,y=region(min(a,c)-r,min(b,e)-r,max(a,c)+r,max(b,e)+r)
  dx,dy=c-a,e-b;den=dx*dx+dy*dy
  f=np.clip(((x-a)*dx+(y-b)*dy)/den,0,1)if den else 0
  mask[i:k,j:l]|=(x-a-f*dx)**2+(y-b-f*dy)**2<r*r
 for z in m.children(d,'zone'):
  ko=m.child(z,'keepout');la=m.child(z,'layers')or m.child(z,'layer')
  if not ko or not la or layer not in la:continue
  tr=m.child(ko,'tracks')
  if not tr or tr[1]!='not_allowed':continue
  ps=[tuple(map(float,q[1:3]))for q in m.children(m.child(m.child(z,'polygon'),'pts'),'xy')]
  i,j,k,l,x,y=region(min(a for a,b in ps),min(b for a,b in ps),max(a for a,b in ps),max(b for a,b in ps))
  inside=np.zeros((k-i,l-j),dtype=bool)
  for (a,b),(c,e)in zip(ps,ps[1:]+ps[:1]):
   if b==e:continue
   inside^=((b>y)!=(e>y))&(x<(c-a)*(y-b)/(e-b)+a)
  mask[i:k,j:l]|=inside
  # Track copper, not just its centreline, must remain outside a rule area.
  margin=width/2+.03
  for (a,b),(c,e) in zip(ps,ps[1:]+ps[:1]):
   i,j,k,l,x,y=region(min(a,c)-margin,min(b,e)-margin,max(a,c)+margin,max(b,e)+margin)
   dx,dy=c-a,e-b;den=dx*dx+dy*dy;f=np.clip(((x-a)*dx+(y-b)*dy)/den,0,1)if den else 0
   mask[i:k,j:l]|=(x-a-f*dx)**2+(y-b-f*dy)**2<margin*margin
 scene=m.cli('locate','--region','0,0,33,48','--limit','3000')
 for p in scene['items']:
  if p['kind']!='pad' or (layer not in p.get('layers',[]) and p.get('type')!='np_thru_hole') or p.get('net')==net:continue
  a,b=p['at'];w,h=p['size_mm'];clear=(.20 if p.get('type')=='np_thru_hole' else .15)+width/2+.03;ang=math.radians(p.get('rotation',0));ww=abs(w*math.cos(ang))+abs(h*math.sin(ang));hh=abs(w*math.sin(ang))+abs(h*math.cos(ang))
  i,j,k,l,x,y=region(a-ww/2-clear,b-hh/2-clear,a+ww/2+clear,b+hh/2+clear);mask[i:k,j:l]=True
 s=tuple(round(v/pitch)for v in start);g=tuple(round(v/pitch)for v in end)
 assert not mask[s]and (goals is not None or not mask[g]),(s,g,'blocked endpoint')
 goalset={tuple(round(v/pitch)for v in p)for p in goals} if goals else {g}
 goalset={p for p in goalset if not mask[p]}
 assert goalset,'all goals blocked'
 def heuristic(p):return 0 if goals else math.hypot(p[0]-g[0],p[1]-g[1])
 queue=[(0,s)];cost={s:0};prev={};dirs=[(x,y)for x in[-1,0,1]for y in[-1,0,1]if x or y]
 while queue:
  _,p=heapq.heappop(queue)
  if p in goalset:g=p;break
  for dx,dy in dirs:
   q=p[0]+dx,p[1]+dy
   if not(0<=q[0]<nx and 0<=q[1]<ny)or mask[q]or(dx and dy and(mask[p[0]+dx,p[1]]or mask[p[0],p[1]+dy])):continue
   v=cost[p]+math.hypot(dx,dy)
   if v<cost.get(q,1e30):cost[q]=v;prev[q]=p;heapq.heappush(queue,(v+heuristic(q),q))
 else:raise RuntimeError('no path')
 path=[g]
 while path[-1]!=s:path.append(prev[path[-1]])
 path.reverse();out=[path[0]]
 for a,p,z in zip(path,path[1:],path[2:]):
  if(p[0]-a[0],p[1]-a[1])!=(z[0]-p[0],z[1]-p[1]):out.append(p)
 out.append(g);return[(round(x*pitch,4),round(y*pitch,4))for x,y in out]
