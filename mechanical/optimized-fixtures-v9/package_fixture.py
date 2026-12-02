"""Package checked CAD, intended print poses, and reproducible common sources."""
from datetime import datetime,timezone
import hashlib,json,zipfile
from fixture_config import ROOT as R,OUT as O,P,G,SOURCE,LAYOUT
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
A=json.loads((O/'validation.json').read_text());V=json.loads((O/'independent-readback-checks.json').read_text())
assert all(c['passed'] for c in A['checks']+V['checks'])
assert V['verification_script_sha256']==sha(SOURCE/'verify_fixture.py'),'Stale verifier'
for n,d in V['artifact_sha256'].items():assert sha(O/n)==d,'Stale artifact '+n
assert sha(R/'parameters.json')==A['parameters_sha256'],'Stale parameters'
assert sha(SOURCE/'build_fixture.py')==A['builder_sha256'],'Stale builder'
for n,d in A['shared_source_sha256'].items():assert sha(SOURCE/n)==d,'Stale common source '+n
for k,d in A['input_sha256'].items():assert sha(R/(P[k] if k in P else 'inputs/connector-endpoints.json'))==d,'Stale input '+k
B=json.loads((O/'assembly-bom-check.json').read_text());assert B['passed']
assert B['native_assembly_sha256']==sha(O/P['native_filename'])
assert B['shopping_list_sha256']==sha(SOURCE/'hardware-shopping-list.csv')
# Bambu Studio plate projects must come from the current STLs and generator.
BS=O/'bambu-studio';M=json.loads((BS/'bambu-plates.json').read_text())
assert M['generator_sha256']==sha(SOURCE/'make_bambu_project.py'),'Stale Bambu generator'
for plate in M['plates']:
 assert sha(BS/plate['file'])==plate['sha256'],'Stale Bambu plate '+plate['file']
 for o in plate['objects']:assert sha(O/o['stl'])==o['stl_sha256'],'Bambu plate built from stale STL '+o['stl']
required=['assembly-bom-check.json','as-built-microphone-coordinates.csv','as-built-check.json','preview.html','print-plan.csv','fastener-bom.csv','assembly-guide.svg','optional-check-datums.csv','nominal-microphone-coordinates.csv','calibration-registration-template.csv','printability-screen.json','stiffness-study.json']
S=json.loads((O/'stiffness-study.json').read_text())
assert S['cad_full_solid_volumes']['v9_one_piece_cm3']==A['parts']['array-frame-one-piece']['volume_cm3_each'],'Stale stiffness study'
for n in required:assert (O/n).is_file(),n
files=sorted([p for p in SOURCE.iterdir() if p.suffix in {'.py','.md','.json','.FCMacro','.csv','.tsv','.sh'}]+[R/'parameters.json']+list(R.glob('*.FCMacro'))+list((R/'inputs').glob('*.json'))+[p for p in O.iterdir() if p.suffix in {'.stl','.step','.FCStd','.csv','.json','.png','.html','.svg'}]+sorted(BS.glob('*.3mf'))+[BS/'bambu-plates.json']+sorted((O/'slices').glob('*.png') if (O/'slices').is_dir() else []))
manifest={'revision':P['revision'],'layout':LAYOUT,'created_utc':datetime.now(timezone.utc).isoformat(),'units':'mm','status':'Corrected design for future prints: real board handedness (2026-12-01), new controller carrier, real ports on the assessed positions. The da116f5 frame is printed (two hand trims; see README, As built, and output/as-built-microphone-coordinates.csv). Physical fit, real cable bends and acoustic calibration pending','files':{str(p.relative_to(SOURCE)):sha(p) for p in files}}
path=SOURCE/('optimized-fixture-v9-'+LAYOUT+'-print-package.zip')
with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED,compresslevel=7) as z:
 for p in files:z.write(p,SOURCE.name+'/'+str(p.relative_to(SOURCE)))
 z.writestr(SOURCE.name+'/package-manifest.json',json.dumps(manifest,indent=2)+'\n')
with zipfile.ZipFile(path) as z:
 assert z.testzip() is None
 for n,d in manifest['files'].items():assert hashlib.sha256(z.read(SOURCE.name+'/'+n)).hexdigest()==d
print(path);print('Verified',len(files),'files;',path.stat().st_size,'bytes; SHA256',sha(path))
