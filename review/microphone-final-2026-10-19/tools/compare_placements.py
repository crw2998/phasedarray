from pathlib import Path
import json,csv,statistics,math
B=Path(__file__).resolve().parent.parent;ROOT=B.parents[1];REL=ROOT/'jlcpcb/module-D2';D=json.loads((B/'supplier/final-placement-data.json').read_text());C={r['Designator']:r for r in csv.DictReader((REL/'jlc-smt-cpl.csv').open())};M={r['Designator']:r for r in csv.DictReader((REL/'jlc-smt-bom.csv').open())};P={p['values']['Designator']:p['values']for p in D['parts']};num=lambda v:float(v.removesuffix('mm'))
assert set(C)==set(M)==set(P) and len(P)==7
x=statistics.median(p['Mid X']-num(C[r]['Mid X'])for r,p in P.items());y=statistics.median(p['Mid Y']-num(C[r]['Mid Y'])for r,p in P.items());rows=[]
for r,p in P.items():
 a=C[r];shift=[p['Mid X']-x-num(a['Mid X']),p['Mid Y']-y-num(a['Mid Y'])];angle=(p['Rotation']-float(a['Rotation']))%360;assert angle==0 and p['LCSC_Component_Code']==M[r]['LCSC Part #']and p['Mount']and p['Layer']=='T'
 rows.append({'ref':r,'code':p['LCSC_Component_Code'],'rotation_deg':p['Rotation'],'angle_difference_mod360':angle,'residual_mm':shift,'residual_length_mm':math.hypot(*shift),'supplier_package_uuid':p['PackageUUID']})
mapping=json.loads((ROOT/'review/jlc-placement/supplier-mappings.json').read_text());m=mapping['supplier_codes']['C5563886'];p=P['MK1'];assert p['PackageUUID']==m['package_uuid'];center=(p['Mid X']-x,-(p['Mid Y']-y));pins=[]
# Supplier local metadata uses screen Y-down. With final90 degrees the CAD transform is(x+y,y-x).
for pin in ['1','2','3','4']:
 xx,yy=m['supplier_pad_local_mm'][pin];pins.append({'pin':pin,'predicted_source_CAD_mm':[center[0]+yy,center[1]-xx]})
ring=[m['supplier_pad_centers_by_number_mm']['5'][i]for i in range(4)];rx=statistics.mean(a for a,b in ring);ry=statistics.mean(b for a,b in ring);port=[center[0]+ry,center[1]-rx];porterr=math.dist(port,[14.68,23])
out={'common_panel_translation_mm':[x,y],'references':rows,'max_residual_mm':max(r['residual_length_mm']for r in rows),'all_exact_codes_angles_side_and_mount_match':True,'MK1_predicted_pins':pins,'MK1_ground_sector_inferred_acoustic_center_CAD_mm':port,'acoustic_alignment_residual_mm':porterr,'alignment_scope':'Supplier library geometry fit; not a claim of physical placement accuracy.'};(B/'placement-comparison.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out,indent=2))
