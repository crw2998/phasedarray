#!/usr/bin/env python3
"""Explicit reviewed path authoring, guarded by current kicad-rs conflict checks.
Usage: manual_copper.py NET LAYER WIDTH 'x,y;x,y;...'
No pad or via positions are inferred. The persisted board is the final authority.
"""
import json,subprocess,sys,uuid
from pathlib import Path
from sexpr import parse,dump,A,children
root=Path(__file__).resolve().parents[1];p=root/'hardware/cal-source-a2.kicad_pcb';exe='/root/workspace/kicad-rs-target/debug/pcbr'
net,layer,width,points=sys.argv[1:];pts=[tuple(map(float,v.split(','))) for v in points.split(';')]
def conflicts():return json.loads(subprocess.check_output([exe,'conflicts','--board',str(p),'--limit','500','--json']))
# Filled polygons are a cache: clear them before guarding new copper, then refill.
# The clearance check otherwise mistakes stale pour copper for a new short.
current=parse(p.read_text())
if any(children(z,'filled_polygon') for z in children(current,'zone')):
 subprocess.run([exe,'unfill','--board',str(p),'--json'],stdout=subprocess.DEVNULL,check=True)
before=conflicts();original=p.read_text();b=parse(original)
for a,z in zip(pts,pts[1:]):
 t=[A('segment'),[A('start'),A(str(a[0])),A(str(a[1]))],[A('end'),A(str(z[0])),A(str(z[1]))],[A('width'),A(width)],[A('layer'),layer],[A('net'),net],[A('uuid'),str(uuid.uuid4())]];b.append(t)
p.write_text(dump(b)+'\n');after=conflicts()
if after['count']>before['count']:
 p.write_text(original);print(json.dumps(dict(kept=False,before=before['count'],after=after),indent=2));sys.exit(1)
print(json.dumps(dict(kept=True,segments=len(pts)-1,before=before['count'],after=after['count']),indent=2))
