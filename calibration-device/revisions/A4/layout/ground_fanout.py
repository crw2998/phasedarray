#!/usr/bin/env python3
"""Find a short paste-safe B-to-plane GND escape; keep only the source-side stub and via."""
import sys,subprocess,json,os,math
from pathlib import Path
from guarded_copper import *
a=tuple(map(float,sys.argv[1].split(',')));before=p.read_text();old=parse(before);ids={str(child(x,'uuid')[1])for k in['segment','via']for x in children(old,k)}
env={**os.environ,'A4_GROUND_FANOUT':'1','A4_START_LAYER':'B.Cu','A4_END_LAYER':'In2.Cu','A4_ROUTE_GRID':'.1','A4_VIA_SIZE':'.46','A4_VIA_DRILL':'.2'}
r=subprocess.run([sys.executable,str(Path(__file__).with_name('route_multilayer.py')),'GND',','.join(map(str,a)),','.join(map(str,a))],capture_output=True,text=True,env=env)
if r.returncode:raise SystemExit(r.stderr)
d=json.loads(r.stdout);layer,ps=d['layer_paths'][0];assert layer=='B.Cu'and d['via_transitions'];endpoint=d['via_transitions'][0]
def dist(q,a,b):
 dx=b[0]-a[0];dy=b[1]-a[1];t=max(0,min(1,((q[0]-a[0])*dx+(q[1]-a[1])*dy)/(dx*dx+dy*dy)))if dx or dy else 0
 return math.hypot(q[0]-a[0]-t*dx,q[1]-a[1]-t*dy)
def on(q):return any(dist(q,a,b)<1e-5 for a,b in zip(ps,ps[1:]))
b=parse(p.read_text());keep=[]
for x in b:
 if not(isinstance(x,list)and x and x[0]in['segment','via'])or str(child(x,'uuid')[1])in ids:keep.append(x);continue
 if x[0]=='via'and math.dist(list(map(float,child(x,'at')[1:])),endpoint)<1e-5:keep.append(x)
 if x[0]=='segment'and child(x,'layer')[1]=='B.Cu'and all(on(tuple(map(float,child(x,k)[1:])))for k in['start','end']):keep.append(x)
p.write_text(dump(keep)+'\n');check=json.loads(subprocess.check_output([exe,'conflicts','--board',str(p),'--limit','500','--json'],stderr=subprocess.DEVNULL))
if check['count']:p.write_text(before);raise RuntimeError(check)
print(json.dumps(dict(source=a,via=endpoint,B_path=ps,via_size_mm=.46,drill_mm=.2,requires_plane_refill=True)))
