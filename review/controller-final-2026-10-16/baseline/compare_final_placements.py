#!/usr/bin/env python3
"""Read-only numerical supplier/frozen E7 comparison; writes only review artifacts."""
from pathlib import Path
import json,csv,statistics,math,hashlib,collections
ROOT=Path(__file__).resolve().parents[3]
OUT=Path(__file__).resolve().parent
SUP=OUT.parent/'supplier'
read=lambda p:json.loads(p.read_text())
parts=read(SUP/'final-device-data.json')['parts']
CPL={x['Designator']:x for x in csv.DictReader((ROOT/'jlcpcb/E7-D1/controller/jlc-smt-cpl.csv').open())}
BOM={x['Designator']:x for x in csv.DictReader((ROOT/'jlcpcb/E7-D1/controller/jlc-smt-bom.csv').open())}
MAP=read(ROOT/'review/jlc-placement/supplier-mappings.json')
base=read(OUT/'baseline.json')
num=lambda x:float(str(x).removesuffix('mm'))
dx=statistics.median(p['values']['Mid X']-num(CPL[p['values']['Designator']]['Mid X'])for p in parts)
dy=statistics.median(p['values']['Mid Y']-num(CPL[p['values']['Designator']]['Mid Y'])for p in parts)
rows=[]
for p in parts:
 v=p['values']; ref=v['Designator']; c=CPL[ref]; b=BOM[ref]; old=MAP['supplier_codes'].get(b['LCSC Part #'],{})
 delta=[v['Mid X']-dx-num(c['Mid X']),v['Mid Y']-dy-num(c['Mid Y'])]
 angle=(float(v['Rotation'])-float(c['Rotation']))%360
 packagechanged=bool(old.get('package_uuid') and old['package_uuid']!=v['PackageUUID'])
 if angle==0: rationale='unchanged modulo360'
 elif ref in ['U4','U25','U26'] and v['PackageUUID']=='9a066f903e65476fa74739d5e9b0ceb9' and float(v['Rotation'])==270:
  rationale='accepted package-coordinate baseline correction: BR package replaced by known BL package; final pin1 remains upper-left'
 else:rationale='UNRESOLVED rotation difference'
 rows.append({'ref':ref,'MPN':b['Manufacturer Part Number'],'code_match':b['LCSC Part #']==v['LCSC_Component_Code'],'mounted':bool(v['Mount']and v['Selective_Mount']),'side':v['Layer'],'uploaded_rotation_deg':float(c['Rotation']),'final_rotation_deg':float(v['Rotation']),'delta_rotation_mod360_deg':angle,'isRevised':v['isRevised'],'final_CPL_equivalent_xy_mm':[v['Mid X']-dx,v['Mid Y']-dy],'position_residual_xy_mm':delta,'position_residual_mm':math.hypot(*delta),'old_package_UUID':old.get('package_uuid'),'new_package_UUID':v['PackageUUID'],'package_changed':packagechanged,'rotation_assessment':rationale,'PolarityMarkQuadrant':v.get('PolarityMarkQuadrant')})
art=read(SUP/'viewer-artwork-data.json'); bomengine=json.loads(json.loads(art['bomMerge'])['data']); pubJ=read(OUT/'J1-api-0-response.txt')['result']['dataStr']; hd=pubJ['head']; jrows=[v for v in rows if v['ref']=='J1'][0]; currenthead=[jrows['final_CPL_equivalent_xy_mm'][0],-jrows['final_CPL_equivalent_xy_mm'][1]]; peg=[]
for s in pubJ['shape']:
 if s.startswith('HOLE~'):
  z=s.split('~'); local=[(float(z[1])-float(hd['x']))*.254,(float(z[2])-float(hd['y']))*.254]
  world=[currenthead[0]-local[0],currenthead[1]-local[1]]
  expected=[13-2.89 if world[0]<13 else 13+2.89,5.79]
  peg.append({'supplier_local_mm':local,'predicted_board_mm':world,'CAD_NPTH_center_mm':expected,'residual_mm':math.dist(world,expected)})
d1=read(OUT/'D1-current-public-library.json')['result']['dataStr']; d1pads=[]
for s in d1['shape']:
 if s.startswith('PAD~'):
  z=s.split('~');d1pads.append({'pin':z[8],'local_mm':[(float(z[2])-float(d1['head']['x']))*.254,(float(z[3])-float(d1['head']['y']))*.254]})
holes=read(OUT.parent/'cam/holes.json')
j1holes=[h for h in holes if h.get('source_kind')=='drill' and abs(h['source_xy'][1]-5.79)<.0001 and min(abs(h['source_xy'][0]-10.11),abs(h['source_xy'][0]-15.89))<.0001]
report={'scope':'Current supplier data captured read-only from JLCONE DFM viewer; no approvals','input_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()for p in [SUP/'final-device-data.json',SUP/'viewer-artwork-data.json',ROOT/'jlcpcb/E7-D1/controller/jlc-smt-cpl.csv',ROOT/'jlcpcb/E7-D1/controller/jlc-smt-bom.csv']},'counts':{'supplier':len(parts),'uploaded':len(CPL),'unique_supplier_refs':len({p['values']['Designator']for p in parts}),'all_exact_codes':all(x['code_match']for x in rows),'all_top_mounted':all(x['mounted']and x['side']=='T'for x in rows),'missing':sorted(set(CPL)-{p['values']['Designator']for p in parts}),'extra':sorted({p['values']['Designator']for p in parts}-set(CPL))},'global_translation_mm':[dx,dy],'rows':rows,'engineer_revised_refs':[x['ref']for x in rows if x['isRevised']],'package_changed_refs':[x['ref']for x in rows if x['package_changed']],'supplier_engine_metadata':bomengine['file_info'],'supplier_image_timestamp':'20261015160327125','image_binding':'Same order IDs and same-second supplier modification time support that Oct15 corrected image depicts current loaded engineering revision; not a cryptographic per-part image binding.','D1_new_package':{'source':'JLCEDA/EasyEDA Official Library','homepage_links':['https://lceda.cn/','https://easyeda.com/'],'url':'https://easyeda.com/api/components/528133b3f54743a18f3af4fdaab4af6e','pads':d1pads,'conclusion':'pad1 and silk cathode band localleft; final180deg places cathode right. No positional shift; source lands larger than supplier library lands. Accept polarity and alignment.'},'U4_U25_U26':{'conclusion':'accept final270deg with newBL package; equivalent physical pin1 upper-left','pin1_local_mm':[-.94996,1.149096],'pin1_final_local_board_mm':[-1.149096,-.94996],'CAD_pin1_local_mm':[-1.1375,-.95],'pin1_residual_mm':math.hypot(-1.149096+1.1375,-.94996+.95)},'J1':{'current_package_head_board_mm':currenthead,'normalized_CPL_shift_board_mm':[jrows['position_residual_xy_mm'][0],-jrows['position_residual_xy_mm'][1]],'pegs':peg,'datasheet_nominal_peg_diameter_mm':.5,'CAD_NPTH_diameter_mm':.6,'actual_CAM_NPTH':j1holes,'CAM_drill_tool_diameter_mm':.65,'CAM_nominal_radial_tool_clearance_mm':.075,'nominal_radial_clearance_mm':.05,'head_Y_for_exact_library_peg_centers_mm':5.79+peg[0]['supplier_local_mm'][1],'conclusion':'Supplier shift improves shell/peg alignment relative to uploaded pad-center-derived CPL, but remaining library peg-center mismatch about0.0565mm exceeds CAD0.05mm radial clearance, but actual NPTH drill tool0.65mm yields0.075mm nominal radial clearance for a0.5mm peg. This is not a demonstrated collision or guaranteed tolerance fit. Ask supplier to confirm physical locating peg and shield-slot fit using actual component datum; do not revert blindly to uploaded CPL. Generic footprint land centers are not exact physical terminal centers.'},'approval_performed':False}
(OUT/'final-placement-numerical-review.json').write_text(json.dumps(report,indent=2)+'\n')
lines=['# Current final placement numerical review','','Current supplier data contains exactly111 unique, mounted, top-side references, all with the uploaded JLC component codes. No missing or extra placements. A common panel translation of('+f'{dx:.6f}, {dy:.6f}'+')mm removes the global coordinate-frame difference.','','## Changes requiring interpretation','','| Ref | Uploaded → final rotation | Package change | Assessment |','|---|---|---|---|']
for v in rows:
 if v['isRevised']or v['package_changed']or v['position_residual_mm']>.001:
  note=v['rotation_assessment']
  if v['ref']=='J1':note='Y shift0.254087mm; needs mechanical-fit confirmation'
  if v['ref']=='D1':note='Cathode remains right; accepted from exact new package pad1/silk geometry'
  lines.append(f"| {v['ref']} | {v['uploaded_rotation_deg']:g}° → {v['final_rotation_deg']:g}° | {'yes'if v['package_changed']else'no'} | {note} |")
lines+=['','U4/U25/U26 package changed from BR orientation to the exact BL package already used by U1. The additional90° compensates that supplier coordinate baseline: final pin1 remains upper-left, within0.0116mm of CAD pin1. This is a correct representation change. C2/C10/R53–R57/R59 simply normalize−90° to270°. `isRevised` is not an error verdict and does not list every change: D1 package and J1 center changes are not flagged.','','D1’s replacement library package has pad1 and cathode band at localleft, so final180° correctly puts cathode right on VBUS_FUSED. Exact code remains C151296/SMF5.0A.','','## J1 mechanical question','','J1 retains its package UUID but moves0.254087mm south/inward relative to the uploaded CPL after removing the panel translation. Current inferred package head is(12.99999,4.64000)mm. Public package locating holes predict peg centers nearY5.845611mm versus source NPTHY5.790000mm, a radial mismatch around0.0565mm including~0.0099mm X. The datasheet nominalØ0.5mm peg in sourceØ0.6mm hole gives0.05mm radial clearance. However, current supplier CAM lists0.60mm finished metadata with an actual0.65mm NON_PLATED drill tool: nominal clearance against that tool is0.075mm, larger than the~0.0565mm modeled mismatch. This is not evidence of a definite mechanical collision. It also does not guarantee seating after hole/peg/placement tolerances. Supplier library lands/holes are a model, not guaranteed physical component datums.','','The shift improves shell-slot and peg agreement relative to the uploaded CPL: old supplier peg prediction was~0.1985mm north of the holes. Accordingly, do not ask them to restore the old CPL without checking actual physical peg/shell geometry. Request supplier confirmation of final datum/centering against both locating pegs and all four shell slots; adjust if required. Ideal centering against the current public package peg model alone would use headY4.584389mm, but that is diagnostic, not an instruction to change machine data blindly.','','## Provenance and limits','','The live engineering metadata says `data_modify_time=2026-10-15 16:03:27.469`, the same second as the saved Doris corrected-image header `[20261015160327125]`, with matching order IDs. This supports the earlier full visual review as evidence for the current loaded engineering revision. It is not an image/data cryptographic binding. Current exported top PCB image still lacks actual component textures.','','Public package geometry source: **JLCEDA/EasyEDA Official Library**, https://lceda.cn/ and https://easyeda.com/. Exact public responses and package UUIDs are preserved alongside this report.','','No supplier order data, design or approvals changed.']
(OUT/'FINAL-PLACEMENT-NUMERICAL-REVIEW.md').write_text('\n'.join(lines)+'\n')
print('revised',report['engineer_revised_refs']);print('packagechanges',report['package_changed_refs']);print('J1',report['J1'])
