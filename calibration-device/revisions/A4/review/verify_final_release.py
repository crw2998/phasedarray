#!/usr/bin/env python3
"""Bind the independent A4 review evidence to its exact source and case exports.

This does not replace the review: it refuses stale or incomplete evidence before
packaging. Supplier assembly approval and physical tests remain separate gates.
"""
from pathlib import Path
import hashlib,json,subprocess

ROOT=Path(__file__).resolve().parents[1]
CASE=ROOT.parents[1]/'enclosure-A4'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(rel):return json.loads((ROOT/rel).read_text())
def violations(r):return r.get('violations',[])+[v for s in r.get('sheets',[])for v in s.get('violations',[])]
def check_hashes(root,hashes):
 for rel,expected in hashes.items():
  assert sha(root/rel)==expected,f'Stale evidence: {root/rel}'

board=ROOT/'hardware/cal-source-a4.kicad_pcb';bh=sha(board)
for path in ['review/erc-rs.json','review/pcb-drc.json','review/native9/erc.json','review/native9/pcb-drc.json']:
 d=read(path)
 assert not violations(d),path
 assert not d.get('unconnected_items',[]),path
 for key in ['errors','warnings','unconnected','unrouted']:
  assert d.get(key,0)==0,(path,key,d.get(key))

fresh=read('review/fresh-generation-check.json');assert fresh['passed']
check_hashes(ROOT,fresh['source_hashes'])
lib=read('review/library-consistency.json');assert lib['passed'] and lib['source_board_sha256']==bh
check_hashes(ROOT,lib['source_sha256'])
assert lib['native_footprints_checked']==95 and lib['accepted_library_warnings']==0
for path in ['review/parent-native-physical.json','review/parent-native-readback.json']:
 d=read(path);assert d['passed']and d['source_sha256']==bh,path
assert read('review/parent-native-readback.json')['footprints']==95
for path in ['review/circuit-check.json','review/native-netcheck.json']:
 d=read(path);assert d['passed']and d['components']==95 and d['nodes']==274,path
for path in ['review/pcb-netlist-check.json','review/pcb-pad-check.json','review/drill-paste-check.json','review/footprint-overrides.json','review/parent-case-mesh-check.json','review/parent-viewer-check.json']:
 assert read(path)['passed'],path
assert read('review/footprint-overrides.json')['board_sha256']==bh

bom=read('review/bom-check.json');assert bom['smt_placements']==65 and bom['distinct_smt_mpns']==29
reuse=read('cost/inventory-reuse-audit.json');assert reuse['a4_bom_sha256']==sha(ROOT/'exports/bom.csv')
assert reuse['reused_unique_types']==17 and reuse['reused_smt_placements']==52
for quote in read('cost/cost-estimates.json'):
 assert quote['bom_sha256']==sha(ROOT/'exports/bom.csv')and not quote['is_supplier_quote']
caps=read('cost/capacitor-window.json');assert caps['conditional_engineering_screen_pass']and caps['bom_sha256']==sha(ROOT/'exports/bom.csv')
for info in caps['evaluated_parts'].values():assert sha(ROOT/'cost'/info['source'])==info['source_sha256']
manifest=read('manufacturing/manifest.json');assert manifest['authoritative_board_sha256']==bh
for rel,info in manifest['files'].items():assert sha(ROOT/'manufacturing'/rel)==info['sha256'],rel

interface=json.loads((CASE/'interface.json').read_text());src=interface['electronics_source']
assert src['bound']and src['board_sha256_at_snapshot']==bh
assert src['placement_map_sha256']==sha(ROOT/'review/mechanical-placements.json')
# The selected C1 has larger primary tolerances than a generic 0402 model.
mechanical=read('review/mechanical-placements.json')
c1=next(c for c in mechanical['components']if c['ref']=='C1')
assert all(c1['max'][i]-c1['min'][i]>=minimum-1e-8 for i,minimum in enumerate([1.20,.70,.70])),c1
casecheck=json.loads((CASE/'output/independent-checks.json').read_text())
assert casecheck['status']=='pass'and casecheck['failures']==0 and casecheck['live_board_checked']and not casecheck['provisional']
assert casecheck['interface_sha256']==sha(CASE/'interface.json')
assert casecheck['native_sha256']==sha(CASE/'output/calibration-source-A4-enclosure.FCStd')
build=json.loads((CASE/'output/build-manifest.json').read_text());check_hashes(CASE,build['inputs']);check_hashes(CASE/'output',build['outputs'])
for item in read('review/parent-case-mesh-check.json')['parts']:
 assert item['sha256']==sha(CASE/'output'/(item['part']+'.stl'))
# Both review archives are deliberately scoped: these are prototype assets, not
# a claim of supplier CPL approval, functioning firmware or measured performance.
casezip=CASE/'calibration-source-A4-enclosure-print-package.zip';assert casezip.is_file()
checkout=Path(subprocess.check_output(['git','rev-parse','--show-toplevel'],cwd=ROOT,text=True).strip())
subprocess.run(['git','diff','--quiet','cb585b7','--','calibration-device/revisions/A3','calibration-device/enclosure-A3'],cwd=checkout,check=True)

skip=lambda p:any(t in ['.history','__pycache__','target']or t.endswith('.history')for t in p.parts)or p.suffix in ['.pyc','.lck','.tmp','.kicad_prl','.zip']or p.name=='.pcbr-lock'
sources={}
for directory in ['hardware','generator','layout','docs','exports','battery','cost']:
 for path in sorted((ROOT/directory).rglob('*')):
  if path.is_file()and not skip(path.relative_to(ROOT)):sources[path.relative_to(ROOT).as_posix()]=sha(path)
reports=['pcb-validation.json','parent-native-physical.json','parent-native-readback.json','parent-case-mesh-check.json','parent-viewer-check.json','circuit-check.json','native-netcheck.json','bom-check.json','erc-rs.json','pcb-drc.json','native9/erc.json','native9/pcb-drc.json','footprint-overrides.json','fresh-generation-check.json','library-consistency.json','metadata-source-check.json','paper-check-source-binding.json','temperature-crosscheck.json','amp-shutdown-window.json','temperature-window-check.json','capacitor-note-update.json','PARENT-REVIEW.md','STYLE-REVIEW.md','final-style-independent.md']
audit=dict(status='pass',scope='Checked prototype CAD and bare-PCB files; supplier assembly review, firmware and physical qualification pending',date='2026-11-06',
 rust_drc_errors=0,rust_drc_warnings=0,native_drc_errors=0,native_drc_warnings=0,rust_erc_errors=0,rust_erc_warnings=0,native_erc_errors=0,native_erc_warnings=0,unconnected=0,case_bound=True,case_geometry_checks=casecheck['checks'],source_sha256=sources,report_sha256={name:sha(ROOT/'review'/name)for name in reports},case_interface_sha256=sha(CASE/'interface.json'),case_native_sha256=casecheck['native_sha256'],case_print_zip_sha256=sha(casezip),prior_A3_unchanged=True,inventory_reuse=dict(exact_types=17,total_types=29,placements=52,total_placements=65),remaining=['Supplier CPL/placement preview and manual battery/NTC/shell-tab process acceptance','Streaming receiver and host sender implementation','Physical electrical, RF, charging, acoustic and mechanical qualification'])
(ROOT/'review/parent-audit.json').write_text(json.dumps(audit,indent=2)+'\n')
print(json.dumps({k:v for k,v in audit.items()if k not in ['source_sha256','report_sha256']},indent=2))
