#!/usr/bin/env python3
"""Guarded paired USB main paths on F.Cu; short uncoupled component launches."""
from pathlib import Path
import os,sys,json,subprocess,uuid,math
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'generator'))
from sexpr import *
p=Path(os.environ.get('A3_BOARD','/root/workspace/.calibration-routing-a3/cal-source-a3.kicad_pcb'));exe='/root/workspace/kicad-rs-target/debug/pcbr'
def sh(args):
 r=subprocess.run([exe,*args,'--board',str(p),'--json'],text=True,capture_output=True)
 try:d=json.loads(r.stdout)
 except:raise RuntimeError(r.stderr+r.stdout)
 if r.returncode:raise RuntimeError(d)
 return d
# Through via launches have no drill in a paste aperture.
vs=[('/USB-C input and data/USB_DP_CONN',(7.5,6.5)),('/USB-C input and data/USB_DN_CONN',(7.5,11.3)),('/USB-C input and data/USB_DP_CONN',(24.6,25)),('/USB-C input and data/USB_DN_CONN',(24.6,29.6))]
for net,at in vs:sh(['via','--net',net,'--at',','.join(map(str,at)),'--via-size','.6','--via-drill','.3'])
# Offset a45degree-compatible centreline by0.21mm to yield0.27width/0.15gap.
cl=[(9,10.5),(12,13.5),(12,21),(17,26),(22.5,26)]
def offset(sign):
 lines=[]
 for a,b in zip(cl,cl[1:]):
  dx=b[0]-a[0];dy=b[1]-a[1];l=math.hypot(dx,dy);n=(sign*.21*dy/l,-sign*.21*dx/l)
  lines.append(((a[0]+n[0],a[1]+n[1]),(dx,dy)))
 pts=[lines[0][0]]
 for (a,u),(b,v)in zip(lines,lines[1:]):
  cr=u[0]*v[1]-u[1]*v[0];t=((b[0]-a[0])*v[1]-(b[1]-a[1])*v[0])/cr;pts.append((a[0]+u[0]*t,a[1]+u[1]*t))
 a,u=lines[-1];last=cl[-1];dx,dy=u;l=math.hypot(dx,dy);pts.append((last[0]+sign*.21*dy/l,last[1]-sign*.21*dx/l));return pts
paths={
'/USB-C input and data/USB_DP_CONN':[(7.5,6.5),(7.5,8.703015)]+offset(1)+[(23.81,25.79),(24.6,25)],
'/USB-C input and data/USB_DN_CONN':[(7.5,11.3),(8.2,11.3)]+offset(-1)+[(23.51,26.21),(24.6,27.3),(24.6,29.6)]}
original=p.read_text();b=parse(original)
for n,pts in paths.items():
 for a,z in zip(pts,pts[1:]):b.append(parse(f'(segment(start {a[0]:.6f} {a[1]:.6f})(end {z[0]:.6f} {z[1]:.6f})(width .27)(layer "F.Cu")(net "{n}")(uuid "{uuid.uuid4()}"))'))
p.write_text(dump(b)+'\n');d=sh(['conflicts','--limit','500'])
if d['count']:p.write_text(original);raise RuntimeError(d)
(root/'review').mkdir(exist_ok=True)
(root/'review/usb-main-paths.json').write_text(json.dumps(dict(layer='F.Cu',width_mm=.27,gap_mm=.15,centerline=cl,paths=paths,through_vias=vs),indent=2)+'\n')
print('USBpairauthored',[(k,sum(math.dist(a,z)for a,z in zip(v,v[1:])))for k,v in paths.items()])
