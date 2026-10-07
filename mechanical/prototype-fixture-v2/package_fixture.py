"""Package only this revision's reviewed source and outputs, with hash manifest."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import zipfile

root=Path(__file__).resolve().parent
names=['README.md','parameters.json','build_fixture.py','verify_fixture.py','make_previews.py','rebuild.FCMacro','package_fixture.py']
files=[root/n for n in names]
suffixes={'.stl','.step','.FCStd','.csv','.json','.png','.html'}
files+=sorted(p for p in (root/'output').iterdir() if p.is_file() and p.suffix in suffixes and '-mesh-debug' not in p.name)
for required in ('validation.json','independent-readback-checks.json','printability-screen.json'):
    assert (root/'output'/required).is_file(), required
manifest={'revision':'prototype-fixture-v2','created_utc':datetime.now(timezone.utc).isoformat(),
          'units':'mm','status':'Prototype print package; slicing, physical fit, stability and installed metrology pending',
          'files':{str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
path=root/'prototype-fixture-v2-print-package.zip'
with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED,compresslevel=7) as z:
    for p in files:z.write(p,root.name+'/'+str(p.relative_to(root)))
    z.writestr(root.name+'/package-manifest.json',json.dumps(manifest,indent=2)+'\n')
with zipfile.ZipFile(path) as z:
    assert z.testzip() is None
    for name,sha in manifest['files'].items():
        assert hashlib.sha256(z.read(root.name+'/'+name)).hexdigest()==sha
print(path)
print('Verified',len(files),'files;',path.stat().st_size,'bytes')
print('SHA256:',hashlib.sha256(path.read_bytes()).hexdigest())
