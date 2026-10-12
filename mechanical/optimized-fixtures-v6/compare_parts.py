"""Check which exported print solids can be reused when switching layouts."""
from pathlib import Path
import hashlib,json
import FreeCAD as App
import Part
ROOT=Path(__file__).resolve().parent
A=ROOT/'variants/long-05/output';B=ROOT/'variants/mass-04/output'
result={'criterion':'Same print-pose bounds within1e-6mm and symmetric solid difference <=1e-5mm3. Numerical CAD comparison; not physical print accuracy.','parts':[]}
for p in sorted(A.glob('*.stl')):
 q=B/p.name;x=Part.read(str(p.with_suffix('.step')));y=Part.read(str(q.with_suffix('.step')))
 delta=max(abs(getattr(x.BoundBox,k)-getattr(y.BoundBox,k)) for k in ('XMin','XMax','YMin','YMax','ZMin','ZMax'))
 difference=None
 if delta<1e-6 and abs(x.Volume-y.Volume)<1e-5:difference=x.cut(y).Volume+y.cut(x).Volume
 result['parts'].append({'part':p.stem,'same_cad_geometry':difference is not None and difference<=1e-5,'max_bounds_difference_mm':delta,'symmetric_difference_mm3':difference,'source_step_sha256':{'long-05':hashlib.sha256(p.with_suffix('.step').read_bytes()).hexdigest(),'mass-04':hashlib.sha256(q.with_suffix('.step').read_bytes()).hexdigest()}})
result['reusable_part_types']=[p['part'] for p in result['parts'] if p['same_cad_geometry']]
(ROOT/'common-parts.json').write_text(json.dumps(result,indent=2)+'\n')
print('Identical print solids:',result['reusable_part_types'],flush=True)
