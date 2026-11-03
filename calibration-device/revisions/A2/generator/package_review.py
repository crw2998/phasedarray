#!/usr/bin/env python3
"""Package checked prototype CAD, sources and reports; no manufacturing claim."""
from pathlib import Path
import hashlib,json,zipfile
R=Path(__file__).resolve().parents[1]
assert json.loads((R/'review/parent-audit.json').read_text())['rust_drc_errors']==0
paths=[R/'README.md']
for directory in ['hardware','generator','docs','exports','review']:
 for p in (R/directory).rglob('*'):
  rel=p.relative_to(R)
  if not p.is_file() or any(q in ['__pycache__','authoring-history','style-candidate','fp-root'] or q.endswith('.history') for q in rel.parts):continue
  if p.suffix in ['.pyc','.lck','.kicad_prl'] or p.name=='package-check.json':continue
  paths.append(p)
paths=sorted(set(paths));hashes={str(p.relative_to(R)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
zp=R/'calibration-source-A2-cad-review.zip'
with zipfile.ZipFile(zp,'w',zipfile.ZIP_DEFLATED) as z:
 for p in paths:z.write(p,str(p.relative_to(R)))
 z.writestr('SHA256SUMS',''.join(f'{h}  {n}\n' for n,h in hashes.items()))
with zipfile.ZipFile(zp) as z:
 for n,h in hashes.items():assert hashlib.sha256(z.read(n)).hexdigest()==h,n
report={'zip':zp.name,'files':len(paths)+1,'verified_members':len(hashes),'bytes':zp.stat().st_size,'sha256':hashlib.sha256(zp.read_bytes()).hexdigest(),'purpose':'prototype CAD review; firmware/physical qualification pending'}
(R/'review/package-check.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
