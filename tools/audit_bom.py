#!/usr/bin/env python3
"""Compare a one-row-per-designator assembly BOM to the frozen source TSV."""
import csv
import json
import sys

source={r['ref']:r for r in csv.DictReader(open(sys.argv[1]),delimiter='\t')}
rows=list(csv.DictReader(open(sys.argv[2])))
def normalized(row):
    # Both released CSV schemas are one row per designator. Candidate B keeps
    # the source field names; candidate A uses assembly-facing column names.
    def field(*names,default=''):
        return next((row[n] for n in names if n in row),default)
    return {
        'ref':field('Designator','ref'),
        'mpn':field('Manufacturer Part Number','mpn'),
        'value':field('Value','value'),
        'quantity':field('Quantity','quantity',default='1'),
        'row':row,
    }
observed={normalized(r)['ref']:normalized(r) for r in rows}
required={r for r,v in source.items()if v['mpn']}
mismatches=[]
for ref in required & observed.keys():
    a=source[ref];b=observed[ref]
    if b['mpn']!=a['mpn']:
        mismatches.append({'ref':ref,'field':'mpn','source':a['mpn'],'assembly':b['mpn']})
    if b['value']!=a['value']:
        mismatches.append({'ref':ref,'field':'value','source':a['value'],'assembly':b['value']})
    if int(b['quantity'])!=1:
        mismatches.append({'ref':ref,'field':'quantity','assembly':b['quantity']})
    if a['dnp']=='DNP' and 'DNP' not in ' '.join(b['row'].values()).upper():
        mismatches.append({'ref':ref,'field':'missing DNP marking'})
print(json.dumps({'source_bom':sys.argv[1],'assembly_bom':sys.argv[2],
    'required_part_rows':len(required),'assembly_rows':len(rows),
    'duplicate_designators':len(rows)!=len(observed),
    'missing_part_rows':sorted(required-observed.keys()),
    'unknown_designators':sorted(observed.keys()-source.keys()),
    'mismatches':mismatches},indent=2))
