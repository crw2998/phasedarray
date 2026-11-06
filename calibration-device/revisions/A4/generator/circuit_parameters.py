"""Read reviewed values from both the current schematic and PCB netlist.

Paper checks must fail when values or topology change, rather than silently
recompute yesterday's constants and claim a pass for a different circuit.
"""
from pathlib import Path
import math,re
from sexpr import parse,child,children
ROOT=Path(__file__).resolve().parents[1]
HW=ROOT/'hardware'
PARTS={}
for path in HW.glob('*.kicad_sch'):
 for s in children(parse(path.read_text()),'symbol'):
  p={str(x[1]):str(x[2]) for x in children(s,'property')}
  PARTS[p['Reference']]=p
NET=parse((HW/'cal-source-a4.net').read_text())
NET_PARTS={str(child(p,'ref')[1]):p for p in children(child(NET,'components'),'comp')}
NODES={}
for net in children(child(NET,'nets'),'net'):
 group=frozenset((str(child(p,'ref')[1]),str(child(p,'pin')[1])) for p in children(net,'node'))
 for node in group:NODES[node]=group

def ohms(value):
 token=value.split('/')[0].strip();m=re.fullmatch(r'(\d+)([RkM])(\d*)',token)
 assert m,('Unsupported resistor annotation',value)
 a,unit,b=m.groups();return (float(a)+(float('0.'+b) if b else 0))*{'R':1,'k':1000,'M':1000000}[unit]
def resistors(expected):
 values={}
 for ref,want in expected.items():
  source=PARTS[ref];entry=NET_PARTS[ref]
  assert child(entry,'value')[1]==source['Value'],(ref,'Stale netlist value; export current source')
  assert '/ 1%' in source['Value'],(ref,'Model requires 1% resistor')
  actual=ohms(source['Value']);assert math.isclose(actual,want,rel_tol=0,abs_tol=1e-8),(ref,actual,want,'Re-review paper model for changed value')
  values[ref]=actual
 return values

def together(*nodes):
 p=[tuple(n.split('.')) for n in nodes]
 assert all(x in NODES for x in p),('Missing circuit node',nodes)
 assert all(NODES[x]==NODES[p[0]] for x in p),('Changed modeled topology',nodes)
