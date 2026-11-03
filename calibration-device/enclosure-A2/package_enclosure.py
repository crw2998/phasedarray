"""Build the reviewed print package and verify every ZIP member by SHA256."""
from pathlib import Path
import json,hashlib,zipfile
R=Path(__file__).resolve().parent;O=R/'output';c=json.loads((R/'interface.json').read_text());v=json.loads((O/'independent-checks.json').read_text())
assert c['status']=='reviewed A2 physical placement','Run final placement sync only after electronics review'
assert v['status']=='PASS' and v['interface_status']==c['status']
for n,h in v['artifact_sha256'].items():assert hashlib.sha256((O/n).read_bytes()).hexdigest()==h,n
for n,h in v['input_sha256'].items():assert hashlib.sha256((R/n).read_bytes()).hexdigest()==h,n
browser=json.loads((O/'browser-check.json').read_text());assert browser['status']=='PASS'
assert browser['preview_html_sha256']==hashlib.sha256((O/'preview.html').read_bytes()).hexdigest()
paths=[p for p in R.iterdir() if p.is_file() and p.name!='package-check.json' and p.suffix in ['.py','.md','.json','.csv','.svg','.step','.FCMacro','.sh']]
paths += [p for p in O.iterdir() if p.suffix in ['.stl','.step','.FCStd','.html','.png','.json','.csv']]
manifest={str(p.relative_to(R)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}
zip_path=R/'calibration-source-A2-enclosure-print-package.zip'
with zipfile.ZipFile(zip_path,'w',zipfile.ZIP_DEFLATED) as z:
 for p in sorted(paths):z.write(p,str(p.relative_to(R)))
 z.writestr('SHA256SUMS', ''.join(f'{h}  {n}\n' for n,h in manifest.items()))
with zipfile.ZipFile(zip_path) as z:
 assert len(z.namelist())==len(paths)+1
 for n,h in manifest.items():assert hashlib.sha256(z.read(n)).hexdigest()==h,n
report={'zip':zip_path.name,'files':len(paths)+1,'bytes':zip_path.stat().st_size,'sha256':hashlib.sha256(zip_path.read_bytes()).hexdigest(),'verified_members':len(manifest)}
(R/'package-check.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
