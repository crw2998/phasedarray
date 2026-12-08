#!/usr/bin/env python3
"""Choose a short clearance-planned F/inner route between prevalidated through vias."""
import sys,json,math
from guarded_copper import add
from fast_plan import plan
net=sys.argv[1];a=tuple(map(float,sys.argv[2].split(',')));b=tuple(map(float,sys.argv[3].split(',')));width=float(sys.argv[4])if len(sys.argv)>4 else .15
options=[]
for layer in ['F.Cu','In2.Cu','In1.Cu']:
 try:
  pts=plan(net,layer,a,b,width);pts[0]=a;pts[-1]=b
  length=sum(math.dist(x,y)for x,y in zip(pts,pts[1:]));options.append((length+(.5 if layer=='In1.Cu' else 0),length,layer,pts))
 except Exception as e:print(layer,str(e),file=sys.stderr)
for _,length,layer,pts in sorted(options):
 d=add(net,layer,width,pts)
 if d['kept']:
  print(json.dumps(dict(net=net,layer=layer,length=length,points=pts,**d)));break
else:raise SystemExit('No clearance-clean route')
