#!/usr/bin/env python3
"""Instance-level documented mechanical footprint corrections, no connectivity edits."""
from pathlib import Path
from sexpr import A,parse,dump,child,children
p=Path(__file__).resolve().parents[1]/'hardware/cal-source-a1.kicad_pcb'
b=parse(p.read_text()); report=[]
for f in children(b,'footprint'):
 rf=next((v[2] for v in children(f,'property') if v[1]=='Reference'),None)
 if rf=='U1':
  for z in children(f,'zone'):
   if len(children(z,'polygon'))==1:
    pts=child(child(z,'polygon'),'pts'); coords=[(float(c[1]),float(c[2])) for c in pts[1:]]
    # Small internal RF exclusion, distinct from the top antenna keepout.
    if max(x for x,y in coords)-min(x for x,y in coords)<5:
     child(child(z,'keepout'),'pads')[1]=A('allowed')
     report.append('U1 small internal exclusion: own GPIO landing pads allowed; tracks/vias/pours remain excluded.')
 if rf=='BT1':
  # Conservative closed rectangle encloses the whole original arcs/lines envelope.
  f[:]=[v for v in f if not (isinstance(v,list) and v and str(v[0]).startswith('fp_') and child(v,'layer') is not None and child(v,'layer')[1] in ['F.CrtYd','B.CrtYd'])]
  f.append(parse('(fp_rect (start -13.45 -10.248) (end 13.45 10.248) (stroke (width 0.05) (type default)) (fill none) (layer "B.CrtYd"))'))
  report.append('BT1 malformed curved courtyard replaced with closed26.9x20.496mm rectangle; copper/body geometry unchanged.')
p.write_text(dump(b)+'\n')
(p.parents[1]/'review/footprint-corrections.txt').write_text('\n'.join(report)+'\n')
