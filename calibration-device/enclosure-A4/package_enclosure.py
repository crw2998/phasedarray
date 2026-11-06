#!/usr/bin/env python3
"""Create a hash-verified case archive; final print packages require PCB binding."""
from pathlib import Path
import json,hashlib,zipfile,argparse
R=Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('--allow-provisional',action='store_true');a=ap.parse_args()
c=json.loads((R/'interface.json').read_text());report=json.loads((R/'output/independent-checks.json').read_text())
assert report['status']=='pass',report['failures']
assert report['interface_sha256']==hashlib.sha256((R/'interface.json').read_bytes()).hexdigest(),'Verification report is stale for this interface'
assert report['native_sha256']==hashlib.sha256((R/'output/calibration-source-A4-enclosure.FCStd').read_bytes()).hexdigest(),'Verification report is stale for these CAD outputs'
browser=json.loads((R/'output/browser-check.json').read_text())
assert browser['status']=='PASS'and browser['preview_html_sha256']==hashlib.sha256((R/'output/preview.html').read_bytes()).hexdigest(),'Browser previews are stale'
assert a.allow_provisional or(c['electronics_source'].get('bound')and not report['provisional']),'Final print package requires final PCB binding'
slug='review'if report['provisional']else'print';out=R/f'calibration-source-A4-enclosure-{slug}-package.zip'
files=[]
for p in sorted(R.rglob('*')):
 if not p.is_file()or any(x in p.parts for x in ['__pycache__','.history']):continue
 if p.suffix in ['.zip','.FCBak','.pyc','.tmp','.view-tmp']or p.name in ['package-check.json','SHA256SUMS','preview-meshes.json','print-meshes.json']:continue
 files.append(p)
manifest={str(p.relative_to(R)):hashlib.sha256(p.read_bytes()).hexdigest()for p in files}
tmp=out.with_suffix('.zip.tmp')
with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED)as z:
 for p in files:z.write(p,str(p.relative_to(R)))
 z.writestr('SHA256SUMS',''.join(f'{sha}  {name}\n'for name,sha in manifest.items()))
with zipfile.ZipFile(tmp)as z:
 for name,sha in manifest.items():assert hashlib.sha256(z.read(name)).hexdigest()==sha,name
tmp.replace(out)
result={'status':'PASS','package':out.name,'provisional':report['provisional'],'payload_entries':len(manifest),'sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'bytes':out.stat().st_size,'all_payload_hashes_verified':True}
(R/'package-check.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
