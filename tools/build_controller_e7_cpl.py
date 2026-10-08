#!/usr/bin/env python3
"""Translate F1/D1 in the validated supplier-mapped CPL; retain other mappings."""
from pathlib import Path
import csv,hashlib,json
import pcbnew
ROOT=Path(__file__).resolve().parent.parent;REV=ROOT/'review/controller-E7'
BOARD=ROOT/'cad/kicad9-pcb/controller-E7/mic-controller.kicad_pcb'
SOURCE=ROOT/'review/jlc-placement/candidate/controller/jlc-smt-cpl.csv'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 previous=json.loads((ROOT/'review/jlc-placement/live-preview/review.json').read_text())['inputs']['controller']['candidate_cpl']['sha256'];assert sha(SOURCE)==previous
 b=pcbnew.LoadBoard(str(BOARD));moves=json.loads((REV/'design-changes.json').read_text())['footprint_moves'];byref={m['ref']:m for m in moves}
 with SOURCE.open() as f:r=csv.DictReader(f);fields=r.fieldnames;rows=list(r)
 assert len(rows)==111;before={r['Designator']:dict(r) for r in rows};changed=[]
 for row in rows:
  ref=row['Designator']
  if ref not in byref:continue
  m=byref[ref];old=before[ref];x=float(old['Mid X'].removesuffix('mm'));y=float(old['Mid Y'].removesuffix('mm'))
  assert abs(x-m['old_mm'][0])<1e-6 and abs(y+m['old_mm'][1])<1e-6
  row['Mid X']=f"{x+m['delta_mm'][0]:g}mm";row['Mid Y']=f"{y-m['delta_mm'][1]:g}mm"
  fp=next(f for f in b.GetFootprints() if f.GetReference()==ref);px,py=pcbnew.ToMM(fp.GetPosition())
  assert abs(float(row['Mid X'][:-2])-px)<1e-6 and abs(float(row['Mid Y'][:-2])+py)<1e-6
  assert row['Rotation']==old['Rotation'] and row['Layer']==old['Layer'];changed.append(dict(ref=ref,before=old,after=dict(row)))
 assert {r['ref'] for r in changed}=={'F1','D1'}
 assert all(row==before[row['Designator']] for row in rows if row['Designator'] not in byref)
 target=REV/'jlc-smt-cpl.csv'
 with target.open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
 report=dict(passed=True,source_board_sha256=sha(BOARD),previous_supplier_cpl_sha256=sha(SOURCE),updated_cpl_sha256=sha(target),SMT_placements=111,changed=changed,other_109_rows_unchanged=True,coordinate_convention='X right, Y up; board CAD Y down. Supplier origins and rotations preserved.')
 (REV/'placement-delta.json').write_text(json.dumps(report,indent=2)+'\n');print('Updated two translated CPL rows; remaining 109 rows and all rotations unchanged')
if __name__=='__main__':main()
