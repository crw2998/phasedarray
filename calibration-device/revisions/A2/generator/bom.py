#!/usr/bin/env python3
import csv
from pathlib import Path
from sexpr import parse,child,children
root=Path(__file__).resolve().parents[1];rows=[]
b=parse((root/'hardware/cal-source-a2.kicad_pcb').read_text());sides={next(p[2] for p in children(f,'property') if p[1]=='Reference'):child(f,'layer')[1] for f in children(b,'footprint')}
for f in (root/'hardware').glob('*.kicad_sch'):
 s=parse(f.read_text())
 for x in children(s,'symbol'):
  d={p[1]:p[2] for p in children(x,'property')}
  ref=d.get('Reference','')
  if ref.startswith(('#','TP')):continue
  rows.append(dict(reference=ref,value=d.get('Value',''),manufacturer_part=d.get('MPN',''),footprint=d.get('Footprint',''),side='bottom' if sides.get(ref)=='B.Cu' else 'top',assembly=d.get('Assembly','SMT')))
rows.sort(key=lambda x:(x['reference'].rstrip('0123456789'),int(''.join(c for c in x['reference'] if c.isdigit()) or 0)))
with (root/'exports/bom.csv').open('w') as out:
 w=csv.DictWriter(out,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
assert all(r['manufacturer_part'] for r in rows)
print('BOM:',len(rows),'physical components; test pads and power symbols excluded')
