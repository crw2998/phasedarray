"""Package the independently checked split fixture with a content hash manifest."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,zipfile
R=Path(__file__).resolve().parent;O=R/'output'
A=json.loads((O/'validation.json').read_text());V=json.loads((O/'independent-readback-checks.json').read_text())
assert all(c['passed'] for c in A['checks']+V['checks'])
assert V['verification_script_sha256']==hashlib.sha256((R/'verify_fixture.py').read_bytes()).hexdigest(),'Stale verifier'
for n,d in V['artifact_sha256'].items():assert hashlib.sha256((O/n).read_bytes()).hexdigest()==d,'Stale artifact '+n
for name,key in [('parameters.json','parameters_sha256'),('build_fixture.py','builder_sha256')]:
 assert hashlib.sha256((R/name).read_bytes()).hexdigest()==A[key], 'Stale '+name
P=json.loads((R/'parameters.json').read_text())
for k,d in A['input_sha256'].items():assert hashlib.sha256((R/P[k]).read_bytes()).hexdigest()==d,'Stale '+k
required=['validation.json','independent-readback-checks.json','printability-screen.json','preview.html','nominal-microphone-coordinates.csv','assembled-survey-template.csv','print-plan.csv','fastener-bom.csv','assembly-guide.svg']
for name in required:assert (O/name).is_file(),name
files=sorted([p for p in R.iterdir() if p.suffix in {'.py','.md','.json','.FCMacro'}]+list((R/'inputs').glob('*.json'))+[p for p in O.iterdir() if p.suffix in {'.stl','.step','.FCStd','.csv','.json','.png','.html','.svg'}])
manifest={'revision':P['revision'],'created_utc':datetime.now(timezone.utc).isoformat(),'units':'mm','status':'Prototype print package; physical fit, slicing, stiffness, cable boots and acoustic qualification pending','files':{str(p.relative_to(R)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
path=R/'prototype-fixture-v5-print-package.zip'
with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED,compresslevel=7) as z:
 for p in files:z.write(p,R.name+'/'+str(p.relative_to(R)))
 z.writestr(R.name+'/package-manifest.json',json.dumps(manifest,indent=2)+'\n')
with zipfile.ZipFile(path) as z:
 assert z.testzip() is None
 for n,d in manifest['files'].items():assert hashlib.sha256(z.read(R.name+'/'+n)).hexdigest()==d
print(path);print('Verified',len(files),'files,',path.stat().st_size,'bytes; SHA256',hashlib.sha256(path.read_bytes()).hexdigest())
