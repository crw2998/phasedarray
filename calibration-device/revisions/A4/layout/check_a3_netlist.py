#!/usr/bin/env python3
"""Prove all PCB logical pad net partitions equal the frozen schematic netlist."""
from pathlib import Path
from collections import defaultdict
import os,sys,json
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'generator'))
from sexpr import parse,child,children
board=Path(os.environ.get('A4_BOARD',str(root/'hardware/cal-source-a4.kicad_pcb')))
b=parse(board.read_text());n=parse((root/'hardware/cal-source-a4.net').read_text())
components={str(child(c,'ref')[1])for c in children(child(n,'components'),'comp')}
expected={str(child(q,'name')[1]):{(str(child(x,'ref')[1]),str(child(x,'pin')[1]))for x in children(q,'node')}for q in children(child(n,'nets'),'net')}
expected={k:v for k,v in expected.items()if v}
actual=defaultdict(set);refs=set()
for f in children(b,'footprint'):
 ref=str(next(x[2]for x in children(f,'property')if x[1]=='Reference'));refs.add(ref)
 for p in children(f,'pad'):
  net=child(p,'net')
  if net and str(net[-1]):actual[str(net[-1])].add((ref,str(p[1])))
assert len(components)==95 and len(expected)==66 and sum(map(len,expected.values()))==274, 'Unexpected or empty source netlist'
problems=[]
for name in sorted(set(expected)|set(actual)):
 e=expected.get(name,set());a=actual.get(name,set())
 if a!=e:problems.append(dict(net=name,missing=sorted(e-a),unexpected=sorted(a-e)))
report=dict(passed=not problems and refs==components,board=str(board),components=len(refs),net_partitions=len(actual),logical_nodes=sum(map(len,actual.values())),missing_components=sorted(components-refs),extra_components=sorted(refs-components),problems=problems)
print(json.dumps(report,indent=2));assert report['passed'], 'PCB differs from schematic netlist'
