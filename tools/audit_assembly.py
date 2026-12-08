#!/usr/bin/env python3
"""Verify a raw CAD-origin CPL export against source BOM/CAD.

This only checks membership, board coordinates, layer and footprint angle. It
does not account for supplier package origins, footprint-to-library rotations,
3D-model offsets, or pin-1 alignment, so a clean report is not PCBA placement
approval. Use tools/build_jlc_placement_candidate.py for the supplier-mapped
candidate and its explicit DFM-preview release gate.
"""
import csv
import json
import sys
from audit_board import parse, children, child, value

source={r['ref']:r for r in csv.DictReader(open(sys.argv[1]),delimiter='\t')}
board=parse(sys.argv[2])
fps={next((p[2]for p in children(f,'property')if p[1]=='Reference'),''):f
     for f in children(board,'footprint')}
rows=list(csv.DictReader(open(sys.argv[3])))
cpl={r['Designator']:r for r in rows}
expected=set()
dnp_metadata=[]
for ref,r in source.items():
    f=fps.get(ref)
    if f is None:
        continue
    attr=child(f,'attr')[1:]
    if r['dnp']=='DNP':
        if not {'dnp','exclude_from_pos_files'}.issubset(attr):
            dnp_metadata.append({'ref':ref,'attributes':attr})
        continue
    if r['mpn'] and 'smd' in attr:
        expected.add(ref)
issues=[]
for ref in expected & cpl.keys():
    f=fps[ref];p=child(f,'at');x,y=map(float,p[1:3]);rot=float(p[3])if len(p)>3 else 0.0
    r=cpl[ref]
    nx=float(r['Mid X'].removesuffix('mm'));ny=float(r['Mid Y'].removesuffix('mm'))
    nr=float(r['Rotation'])
    if abs(nx-x)>0.00011 or abs(ny+y)>0.00011 or abs((nr-rot+180)%360-180)>0.001:
        issues.append({'ref':ref,'CAD_xy_rot':[x,y,rot],'CPL_xy_rot':[nx,ny,nr]})
    expected_layer='top'if value(f,'layer')=='F.Cu'else'bottom'
    if r['Layer'].lower()!=expected_layer:
        issues.append({'ref':ref,'expected_layer':expected_layer,'CPL_layer':r['Layer']})
print(json.dumps({'audit_scope':'raw CAD origin/angle export equality only; supplier transforms and pin-1 alignment are not checked',
                  'supplier_transform_checked':False,
                  'source_bom':sys.argv[1],'board':sys.argv[2],'cpl':sys.argv[3],
                  'expected_SMT_parts':len(expected),'CPL_parts':len(rows),
                  'duplicate_CPL_refs':len(rows)!=len(cpl),
                  'missing_SMT_parts':sorted(expected-cpl.keys()),
                  'unexpected_CPL_parts':sorted(cpl.keys()-expected),
                  'coordinate_rotation_layer_mismatches':issues,
                  'DNP_CAD_metadata_mismatches':dnp_metadata},indent=2))
