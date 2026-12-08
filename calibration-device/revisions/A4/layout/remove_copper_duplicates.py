#!/usr/bin/env python3
"""Remove only identical/overlapping collinear same-net, same-width track records.
The union of the physical copper is unchanged; refill/DRC is still required.
"""
from pathlib import Path
import sys,json,math,collections
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'generator'));from sexpr import *
p=Path(sys.argv[1]);b=parse(p.read_text());report=[]
def pt(s,k):return tuple(map(float,child(s,k)[1:3]))
def group(s):return(str(child(s,'net')[-1]),str(child(s,'layer')[1]),float(child(s,'width')[1]))
while True:
 ss=children(b,'segment');change=False
 for i,s in enumerate(ss):
  a,z=pt(s,'start'),pt(s,'end');dx,dy=z[0]-a[0],z[1]-a[1];length=math.hypot(dx,dy)
  if length<1e-8:b.remove(s);report.append(dict(type='zero_length',removed=str(child(s,'uuid')[1])));change=True;break
  ux,uy=dx/length,dy/length
  for q in ss[i+1:]:
   if group(s)!=group(q):continue
   c,d=pt(q,'start'),pt(q,'end')
   if any(abs((v[0]-a[0])*uy-(v[1]-a[1])*ux)>1e-7 for v in [c,d]):continue
   tc,td=[(v[0]-a[0])*ux+(v[1]-a[1])*uy for v in [c,d]];lo,hi=sorted([tc,td])
   overlap=min(length,hi)-max(0,lo)
   if overlap<=1e-7:continue
   points=[a,z,c,d];first=min(points,key=lambda v:(v[0]-a[0])*ux+(v[1]-a[1])*uy);last=max(points,key=lambda v:(v[0]-a[0])*ux+(v[1]-a[1])*uy)
   child(s,'start')[1:]=[A(str(v))for v in first];child(s,'end')[1:]=[A(str(v))for v in last];b.remove(q);report.append(dict(type='collinear_overlap',net=group(s)[0],layer=group(s)[1],kept=str(child(s,'uuid')[1]),removed=str(child(q,'uuid')[1]),overlap_mm=overlap));change=True;break
  if change:break
 if not change:break
p.write_text(dump(b)+'\n');print(json.dumps(dict(removed_records=len(report),edits=report),indent=2))
