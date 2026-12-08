#!/usr/bin/env python3
"""Append final gate ECO from frozen netlist, without touching existing copper/identities."""
from pathlib import Path
import sys,subprocess,json
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'generator'))
from sexpr import *
work=Path('/root/workspace/.calibration-routing-a4');p=work/'cal-source-a4.kicad_pcb';t=work/'gate-import.kicad_pcb';exe='/root/workspace/kicad-rs-target/debug/pcbr'
subprocess.run([exe,'init','--net',str(root/'hardware/cal-source-a4.net'),'--fp-dir',str(work/'fp-root'),'--outline','33x48','--layers','4','--out',str(t),'--json'],stdout=subprocess.DEVNULL,check=True)
b=parse(p.read_text());fresh=parse(t.read_text())
def ref(f):return next(v[2]for v in children(f,'property')if v[1]=='Reference')
old={str(ref(f)):f for f in children(b,'footprint')};new={str(ref(f)):f for f in children(fresh,'footprint')};assert set(new)-set(old)=={'U7','C23','R24'}
for rf in sorted(set(new)-set(old)):b.append(new[rf])
changes=[]
for rf,f in old.items():
 nf=new[rf]
 for k in ['Value','MPN','LCSC']:
  a=next((q for q in children(f,'property')if q[1]==k),None);z=next((q for q in children(nf,'property')if q[1]==k),None)
  if a and z and a[2]!=z[2]:changes.append((rf,k,a[2],z[2]));a[2]=z[2]
 if rf=='R21':
  for q in children(f,'pad'):
   if q[1]=='1':child(q,'net')[:]=child(next(v for v in children(nf,'pad')if v[1]=='1'),'net');changes.append((rf,'pin1newnet',str(child(q,'net'))))
assert len(children(b,'footprint'))==90
p.write_text(dump(b)+'\n');(work/'gate-eco-changes.json').write_text(json.dumps(changes,indent=2)+'\n')
plan=[dict(ref='U7',x=6,y=39,rot=0),dict(ref='C23',x=8.9,y=40.5,rot=270),dict(ref='R24',x=13.9,y=36.3,rot=90)]
for v in plan:subprocess.run([exe,'place','--board',str(p),'--ref',v['ref'],'--at',f"{v['x']},{v['y']}",'--rot',str(v['rot']),'--side','bottom','--json'],stdout=subprocess.DEVNULL,check=True)
# R21 SD side was the only routed pad on either moved resistor. Rip that one net before moving.
subprocess.run([exe,'rip','--board',str(p),'--net','/Speaker output/AMP_SD','--include-vias','--json'],stdout=subprocess.DEVNULL,check=True)
for rf,x,y,a in [('R21',9,36,0),('R22',3,38,90)]:subprocess.run([exe,'place','--board',str(p),'--ref',rf,'--at',f'{x},{y}','--rot',str(a),'--json'],stdout=subprocess.DEVNULL,check=True)
print('Appended3gateECOparts;90FP; oldKIIDs/othercopperpreserved')
