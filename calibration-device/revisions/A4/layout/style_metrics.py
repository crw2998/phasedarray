#!/usr/bin/env python3
"""Read before/after routing geometry; the DRC reports remain separate gates."""
from pathlib import Path
import sys,json,math,hashlib,collections,argparse
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'generator'))
from sexpr import parse,child,children
parser=argparse.ArgumentParser();parser.add_argument('before',type=Path);parser.add_argument('after',type=Path);a=parser.parse_args()
def metrics(p):
 b=parse(p.read_text());nets=collections.defaultdict(lambda:dict(length_mm=0,segments=0,vias=0));keys=collections.Counter();zero=[];slants=[]
 for s in children(b,'segment'):
  n=str(child(s,'net')[-1]);x,z=[tuple(map(float,child(s,k)[1:3]))for k in ['start','end']];length=math.dist(x,z);nets[n]['length_mm']+=length;nets[n]['segments']+=1;keys[(n,str(child(s,'layer')[1]),float(child(s,'width')[1]),*sorted([x,z]))]+=1
  if length<1e-7:zero.append(str(child(s,'uuid')[1]))
  dx,dy=abs(z[0]-x[0]),abs(z[1]-x[1])
  if min(dx,dy)>.005 and abs(dx-dy)>.01 and length>2:slants.append(dict(net=n,layer=str(child(s,'layer')[1]),start=x,end=z,length_mm=length))
 for v in children(b,'via'):nets[str(child(v,'net')[-1])]['vias']+=1
 for q in nets.values():q['length_mm']=round(q['length_mm'],6)
 return dict(sha256=hashlib.sha256(p.read_bytes()).hexdigest(),footprints=len(children(b,'footprint')),segments=len(children(b,'segment')),vias=len(children(b,'via')),total_length_mm=round(sum(v['length_mm']for v in nets.values()),6),exact_duplicate_segments=sum(n-1 for n in keys.values()if n>1),zero_length_segments=zero,non45_segments_over2mm=slants,nets=dict(sorted(nets.items())))
r=dict(before=metrics(a.before),after=metrics(a.after),scope='Total copper centreline and physical via counts per net, including probe branches. The inventory ECO adds components/nets, so overall length alone is not a routing quality score. Short non45 pad fanouts can be intentional; visual review and actual clearance checks are independent.')
print(json.dumps(r,indent=2));assert not r['after']['exact_duplicate_segments']and not r['after']['zero_length_segments']
