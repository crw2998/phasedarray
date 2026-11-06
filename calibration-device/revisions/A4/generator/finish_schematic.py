#!/usr/bin/env python3
"""Hide redundant stacked-pin artwork, keeping every electrical pin and UUID."""
import sys
from pathlib import Path
from sexpr import A,parse,dump,child,children
root=Path(sys.argv[1])
def finish(node):
    if not isinstance(node,list):return
    if node and node[0]=='symbol':
        positions=set()
        for pin in children(node,'pin'):
            at=child(pin,'at')
            if at is None:continue
            key=tuple(at[1:])
            if key in positions:
                hide=child(pin,'hide')
                if hide is None:pin.append([A('hide'),A('yes')])
                else:hide[1]=A('yes')
            positions.add(key)
    for v in node:finish(v)
for f in root.iterdir():
    if f.suffix in {'.kicad_sch','.kicad_sym'}:
        doc=parse(f.read_text());finish(doc)
        # The reviewed drawing extents use ISO A3 landscape, including titleblock.
        if f.suffix=='.kicad_sch':
            paper=child(doc,'paper')
            if paper is None:doc.append([A('paper'),'A3'])
            else:paper[1:] = ['A3']
            # Procurement/sourcing metadata belongs in properties, not on paper.
            for sym in children(doc,'symbol'):
                for prop in children(sym,'property'):
                    if str(prop[1]) in {'Reference','Value'}:continue
                    ef=child(prop,'effects')
                    if ef is None:continue
                    hi=child(ef,'hide')
                    if hi is None:ef.append([A('hide'),A('yes')])
                    else:hi[1]=A('yes')
                    old=child(prop,'hide')
                    if old is not None:prop.remove(old)
        # Power labels on left-facing IC pins must read outside the pin stub.
        for lab in children(doc,'global_label'):
            if lab[1]!='VSYS':continue
            loc=child(lab,'at'); q=tuple(float(x) for x in loc[1:3])
            for wire in children(doc,'wire'):
                pts=children(child(wire,'pts'),'xy'); pp=[tuple(float(x) for x in p[1:3]) for p in pts]
                if q not in pp:continue
                other=pp[1] if pp[0]==q else pp[0]
                if other[1]==q[1] and other[0]>q[0]:
                    loc[3]=A('180'); ef=child(lab,'effects'); just=child(ef,'justify')
                    if just is None:ef.append([A('justify'),A('right')])
                    else:just[1:]=[A('right')]
        for sym in children(doc,'symbol'):
            props={str(c[1]):c for c in children(sym,'property')}
            if str(props.get('Reference',['','',''])[2]).startswith('#FLG'):
                ef=child(props['Value'],'effects'); hi=child(ef,'hide')
                if hi is None:ef.append([A('hide'),A('yes')])
        f.write_text(dump(doc)+'\n')
# Connect hierarchical ports at the circuit and group the shutdown block.
from polish_schematic import polish
polish(root)
# The resolved presentation belongs in the libraries as well as sheet caches.
from sync_symbol_libraries import synchronize
synchronize(root)
# Native CLI resolves the project's library tables only when a project exists.
# Never replace an existing project's routing rules or ERC settings.
project=root/'cal-source-a4.kicad_pro'
if not project.exists():
    project.write_text('{\n  "meta": {\n    "version": 3\n  }\n}\n')
