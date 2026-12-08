#!/usr/bin/env python3
"""Export the actual schematic BOM; match MPN exactly to captured JLC catalog."""
import csv,json,re
from pathlib import Path
from sexpr import parse,child,children
ROOT=Path(__file__).resolve().parents[1]
CAT={x['componentModelEn']:x for x in json.loads((ROOT/'cost/selected-parts.json').read_text())}
catalog={}
for folder in ['catalog-2026-11-06','catalog-live-2026-11-06']:
    for f in (ROOT/'cost'/folder).glob('*.json'):
        for item in (json.loads(f.read_text()).get('data',{}).get('componentPageInfo') or {}).get('list') or []:
            catalog[item['componentCode']]=item
rows=[]
for f in (ROOT/'hardware').glob('*.kicad_sch'):
    d=parse(f.read_text())
    for item in children(d,'symbol'):
        fields={str(p[1]):str(p[2]) for p in children(item,'property')}
        rf=fields.get('Reference','')
        if rf.startswith(('#','TP')):continue
        mpn=fields.get('MPN','');assert mpn,(f,rf)
        off=rf in {'J3','LS1','BT1'}
        # Literal inventory C-code wins; verify its manufacturer identity exactly.
        code=fields.get('LCSC','')
        if code:
            cat=catalog.get(code,{})
            if not cat:
                candidate=CAT.get(mpn,{})
                if candidate.get('componentCode')==code:cat=candidate
            if cat:assert cat.get('componentModelEn')==mpn,(rf,'Explicit LCSC/MPN mismatch',code,mpn,cat.get('componentModelEn'))
            else:assert off,(rf,'No saved catalog record',code)
        else:cat=CAT.get(mpn,{})
        assert off or cat,(rf,mpn,'No exact stock-approved MPN match')
        rows.append(dict(reference=rf,value=fields['Value'],manufacturer_part=mpn,manufacturer=cat.get('componentBrandEn',fields.get('Manufacturer','Semitec' if rf=='J3' else 'PUI Audio')),lcsc=cat.get('componentCode',fields.get('LCSC','')),footprint=fields['Footprint'],assembly=('Post-reflow protected battery; fit crimped PH plug' if rf=='BT1' else ('Hand-fit cell-contact NTC and two wires' if rf=='J3' else ('Hand-fit speaker and two wires' if rf=='LS1' else 'SMT bottom'))),sheet=f.stem))
rows.sort(key=lambda r:(re.sub(r'\d','',r['reference']),int(re.sub(r'\D','',r['reference']))))
(ROOT/'exports').mkdir(exist_ok=True)
with (ROOT/'exports/bom.csv').open('w') as f:
    w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
summary=dict(schematic_parts=len(rows),smt_placements=sum(x['assembly']=='SMT bottom' for x in rows),offboard_parts=3,excluded_from_pcb_parts=1,distinct_smt_mpns=len({r['manufacturer_part'] for r in rows if r['assembly']=='SMT bottom'}),testpads_excluded=True)
(ROOT/'review/bom-check.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2))
