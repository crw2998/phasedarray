#!/usr/bin/env python3
"""Guarded four-layer path search with paste-safe through-via transitions."""
from pathlib import Path
import numpy as np,sys,json,math,heapq,subprocess,uuid,os
from guarded_copper import *
net=sys.argv[1];start=tuple(map(float,sys.argv[2].split(',')));end=tuple(map(float,sys.argv[3].split(',')));width=.15
rip=set(sys.argv[4:]);original=p.read_text();doc=parse(original)
if rip:doc[:]=[v for v in doc if not(isinstance(v,list)and v and v[0]=='segment'and child(v,'net')[-1]==net and child(v,'layer')[1]in rip)]
p.write_text(dump(doc)+'\n')
try:
 layers=['F.Cu','In2.Cu','In1.Cu','B.Cu'];pitch=float(os.environ.get('A3_ROUTE_GRID','.2'));nx,ny=round(33/pitch)+1,round(48/pitch)+1;track=np.zeros((4,nx,ny),dtype=bool);vm=np.zeros((nx,ny),dtype=bool);via_size=float(os.environ.get('A3_VIA_SIZE','.6'));via_drill=float(os.environ.get('A3_VIA_DRILL','.3'));vc=via_size/2;dr=via_drill/2
 tb=math.ceil((.25+width/2+.03)/pitch);vb=math.ceil((.25+vc+.03)/pitch);track[:,:tb,:]=True;track[:,-tb:,:]=True;track[:,:,:tb]=True;track[:,:,-tb:]=True;vm[:vb,:]=True;vm[-vb:,:]=True;vm[:,:vb]=True;vm[:,-vb:]=True
 def region(a,b,c,d):
  i=max(0,math.floor(a/pitch));j=max(0,math.floor(b/pitch));k=min(nx,math.ceil(c/pitch)+1);l=min(ny,math.ceil(d/pitch)+1)
  return i,j,k,l,np.arange(i,k)[:,None]*pitch,np.arange(j,l)[None,:]*pitch
 def disk(mask,a,b,r):
  i,j,k,l,x,y=region(a-r,b-r,a+r,b+r);mask[i:k,j:l]|=(x-a)**2+(y-b)**2<r*r
 def line(mask,a,b,c,d,r):
  i,j,k,l,x,y=region(min(a,c)-r,min(b,d)-r,max(a,c)+r,max(b,d)+r);dx=c-a;dy=d-b;den=dx*dx+dy*dy;t=np.clip(((x-a)*dx+(y-b)*dy)/den,0,1)if den else 0
  mask[i:k,j:l]|=(x-a-t*dx)**2+(y-b-t*dy)**2<r*r
 def rectangle(mask,a,b,c,d,margin):
  i,j,k,l,x,y=region(a-margin,b-margin,c+margin,d+margin);mask[i:k,j:l]=True
 ownvias=[]
 for v in children(doc,'via'):
  a,b=map(float,child(v,'at')[1:3]);r=float(child(v,'size')[1])/2
  if child(v,'net')[-1]==net:
   ownvias.append((a,b));disk(vm,a,b,float(child(v,'drill')[1])/2+dr+.25+.03);continue
  for m in track:disk(m,a,b,r+width/2+.15+.04)
  disk(vm,a,b,r+vc+.15+.04)
 for v in children(doc,'segment'):
  if child(v,'net')[-1]==net:continue
  a,b=map(float,child(v,'start')[1:3]);c,d=map(float,child(v,'end')[1:3]);r=float(child(v,'width')[1])/2
  line(track[layers.index(child(v,'layer')[1])],a,b,c,d,r+width/2+.15+.04);line(vm,a,b,c,d,r+vc+.15+.04)
 scene=json.loads(subprocess.check_output([exe,'locate','--board',str(p),'--region','0,0,33,48','--limit','3000','--json'],stderr=subprocess.DEVNULL));pasteids=set()
 for f in children(doc,'footprint'):
  ref=str(next(v[2]for v in children(f,'property')if v[1]=='Reference'))
  for q in children(f,'pad'):
   if any('Paste'in str(x)for x in child(q,'layers')[1:]):pasteids.add(ref+'.'+str(q[1]))
 for q in scene['items']:
  if q['kind']!='pad':continue
  a,b,c,d=q['bbox_mm'];same=q.get('net')==net;npth=q.get('type')=='np_thru_hole'
  if not same:
   for i,layer in enumerate(layers):
    if layer in q['layers'] or npth:rectangle(track[i],a,b,c,d,width/2+(.2 if npth else .15)+.04)
   rectangle(vm,a,b,c,d,vc+(.2 if npth else .15)+.04)
  if q.get('ref','').split('#')[0]in pasteids:rectangle(vm,a,b,c,d,dr+.2+.04)
 # Unplated holes traverse every layer even if a viewer lists only outer copper aliases.
 for f in children(doc,'footprint'):
  at=child(f,'at');fx,fy=map(float,at[1:3]);ang=math.radians(float(at[3])if len(at)>3 else 0)
  for q in children(f,'pad'):
   if q[2]!='np_thru_hole':continue
   aa=child(q,'at');lx,ly=map(float,aa[1:3]);a=fx+lx*math.cos(ang)+ly*math.sin(ang);b=fy-lx*math.sin(ang)+ly*math.cos(ang);sz=child(q,'size');r=max(map(float,sz[1:]))/2
   for mask in track:disk(mask,a,b,r+width/2+.2+.04)
   disk(vm,a,b,r+vc+.2+.04)
 # Protect both actual track and drill rule areas, including the USB reference corridor.
 for z in children(doc,'zone'):
  ko=child(z,'keepout');la=child(z,'layers')or child(z,'layer')
  if not ko or not la:continue
  ps=[tuple(map(float,v[1:3]))for v in child(child(z,'polygon'),'pts')[1:]]
  for mask,margin,active in [(vm,vc+.04,bool(child(ko,'vias')and child(ko,'vias')[1]=='not_allowed'))]+[(track[i],width/2+.04,layer in la and bool(child(ko,'tracks')and child(ko,'tracks')[1]=='not_allowed'))for i,layer in enumerate(layers)]:
   if not active:continue
   aa=min(x for x,y in ps);bb=min(y for x,y in ps);cc=max(x for x,y in ps);dd=max(y for x,y in ps);i,j,k,l,x,y=region(aa-margin,bb-margin,cc+margin,dd+margin);inside=np.zeros((k-i,l-j),bool)
   for(a,b),(c,d)in zip(ps,ps[1:]+ps[:1]):
    if b!=d:inside^=((b>y)!=(d>y))&(x<(c-a)*(y-b)/(d-b)+a)
    line(mask,a,b,c,d,margin)
   mask[i:k,j:l]|=inside
 s=tuple(round(x/pitch)for x in start);g=tuple(round(x/pitch)for x in end);owncells={(round(a/pitch),round(b/pitch))for a,b in ownvias}
 # Existing plated vias already connect all four layers; no extra drill is needed.
 for a,b in ownvias:
  i,j=round(a/pitch),round(b/pitch)
  if 0<=i<nx and 0<=j<ny:vm[i,j]=False
 queue=[];cost={};prev={};
 if os.environ.get('A3_END_LAYER') and not os.environ.get('A3_GROUND_FANOUT'):
  gl=layers.index(os.environ['A3_END_LAYER'])
  assert not track[gl,g[0],g[1]], f'target grid cell {g} blocked on {layers[gl]}; use a finer grid for a fine-pitch pad'
 dirs=[(a,b)for a in[-1,0,1]for b in[-1,0,1]if a or b]
 for l in range(4):
  if os.environ.get('A3_START_LAYER') and layers[l]!=os.environ['A3_START_LAYER']:continue
  if not track[l,s[0],s[1]]:q=(l,*s);cost[q]=0;heapq.heappush(queue,(0,q))
 assert queue,'all source layers blocked'
 while queue:
  _,q=heapq.heappop(queue);l,x,y=q
  if (os.environ.get('A3_GROUND_FANOUT') and l!=3) or ((x,y)==g and (not os.environ.get('A3_END_LAYER') or layers[l]==os.environ['A3_END_LAYER'])):goal=q;break
  options=[]
  for dx,dy in dirs:
   a=x+dx;b=y+dy
   if not(0<=a<nx and 0<=b<ny)or track[l,a,b]or(dx and dy and(track[l,x+dx,y]or track[l,x,y+dy])):continue
   options.append(((l,a,b),math.hypot(dx,dy)*pitch))
  if not vm[x,y]:
   for ll in range(4):
    if ll!=l and not track[ll,x,y]:options.append(((ll,x,y),0 if(x,y)in owncells else 3.0))
  for t,step in options:
   v=cost[q]+step
   if v<cost.get(t,1e99):cost[t]=v;prev[t]=q;heapq.heappush(queue,(v+(0 if os.environ.get('A3_GROUND_FANOUT') else pitch*math.hypot(t[1]-g[0],t[2]-g[1])),t))
 else:raise RuntimeError('no multi-layer path')
 states=[goal]
 while states[-1]in prev:states.append(prev[states[-1]])
 states.reverse();groups=[];vias=[];ll=states[0][0];points=[start]
 for a,z in zip(states,states[1:]):
  xy=(round(z[1]*pitch,6),round(z[2]*pitch,6))
  if z[0]!=a[0]:groups.append((layers[ll],points));vias.append(xy);ll=z[0];points=[xy]
  elif xy!=points[-1]:points.append(xy)
 points[-1]=end;groups.append((layers[ll],points));count=0
 for layer,pts in groups:
  if len(pts)<2:continue
  simple=[pts[0]]
  for a,q,z in zip(pts,pts[1:],pts[2:]):
   cross=(q[0]-a[0])*(z[1]-q[1])-(q[1]-a[1])*(z[0]-q[0])
   if abs(cross)>1e-7:simple.append(q)
  simple.append(pts[-1])
  for a,z in zip(simple,simple[1:]):
   if math.dist(a,z)<1e-7:continue
   doc.append(parse(f'(segment(start {a[0]} {a[1]})(end {z[0]} {z[1]})(width {width})(layer "{layer}")(net "{net}")(uuid "{uuid.uuid4()}"))'));count+=1
 for xy in vias:
  if any(math.dist(xy,q)<.16 for q in ownvias):continue
  doc.append(parse(f'(via(at {xy[0]} {xy[1]})(size {via_size})(drill {via_drill})(layers "F.Cu" "B.Cu")(net "{net}")(uuid "{uuid.uuid4()}"))'));ownvias.append(xy)
 p.write_text(dump(doc)+'\n');check=json.loads(subprocess.check_output([exe,'conflicts','--board',str(p),'--limit','500','--json'],stderr=subprocess.DEVNULL))
 if check['count']:raise RuntimeError(check)
 print(json.dumps(dict(net=net,segments=count,via_transitions=vias,cost=cost[goal],layer_paths=groups)))
except BaseException:
 p.write_text(original);raise
