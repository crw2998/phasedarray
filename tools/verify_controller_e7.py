#!/usr/bin/env python3
"""Independent source, declared-delta, controlled-route and release checks for E7."""
from pathlib import Path
import hashlib,json
import pcbnew
from shapely.geometry import Point
from shapely.ops import unary_union
from audit_board import parse,children,snapshot,normalized
from verify_controller_e5 import pour,polys,entries
from revise_controller_e5 import USB,SD
from revise_controller_e7 import describe
ROOT=Path(__file__).resolve().parent.parent;REVIEW=ROOT/'review/controller-E7'
OLD=ROOT/'cad/kicad9-pcb/controller-E6/mic-controller.kicad_pcb';NEW=ROOT/'cad/kicad9-pcb/controller-E7/mic-controller.kicad_pcb';checks=[]
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check(name,condition,detail=None):
 checks.append(dict(name=name,passed=bool(condition),detail=detail));assert condition,name

def main():
 change=json.loads((REVIEW/'design-changes.json').read_text())
 check('Preserved E6 snapshot',digest(OLD)=='5e109b439c1f0b7bce010c81432ef6c5937dec33e8c6750b4a6024ae7dece547')
 check('New CAD matches recorded snapshot',digest(NEW)==change['board_sha256'])
 check('Microphone D1 preserved',digest(ROOT/'cad/kicad9-pcb/module/mic-module.kicad_pcb')=='c93cde10f9fc0dfc9647c74d383bb54ede736c36f1c77c758b87a24aac60e962')
 a,b=map(parse,[OLD,NEW]);sa,sb=map(snapshot,[a,b]);check('All pad assignments preserved',sa['pads']==sb['pads'])
 for ref,old in sa['placements'].items():
  expected=[float(v) for v in old];actual=[float(v) for v in sb['placements'][ref]]
  if ref in ['F1','D1']:expected[0]-=1;expected[1]+=1.5
  check('Only requested component translation '+ref,expected==actual)
 check('Stackup and layer order preserved',children(a,'setup')[0][1]==children(b,'setup')[0][1] and children(a,'layers')==children(b,'layers'))
 for key in ['gr_line','gr_arc','gr_rect','gr_circle','gr_poly','arc']:check(key+' mechanical geometry preserved',entries(a,key)==entries(b,key))
 for fa in children(a,'footprint'):
  ref=next(p[2] for p in children(fa,'property') if p[1]=='Reference');fb=next(f for f in children(b,'footprint') if any(p[1:3]==['Reference',ref] for p in children(f,'property')))
  trim=lambda f:[v for v in f if not(isinstance(v,list) and v and v[0]=='at')]
  namesa={n[1]:n[2] for n in children(a,'net')};namesb={n[1]:n[2] for n in children(b,'net')}
  check('Footprint local pad/courtyard geometry preserved '+ref,normalized(trim(fa),namesa)==normalized(trim(fb),namesb))
 before,after=map(lambda p:pcbnew.LoadBoard(str(p)),[OLD,NEW]);ta={t.m_Uuid.AsString():describe(t,before) for t in before.GetTracks()};tb={t.m_Uuid.AsString():describe(t,after) for t in after.GetTracks()}
 removed=set(ta)-set(tb);added=set(tb)-set(ta);changed={k for k in ta.keys()&tb.keys() if ta[k]!=tb[k]}
 check('Every removed track/via declared',removed=={r['uuid'] for r in change['removed_tracks']})
 check('Every added track declared',added=={r['uuid'] for r in change['added_tracks']})
 check('Every edited track/via declared',changed=={r['before']['uuid'] for r in change['changed_tracks']})
 for uid,t in ta.items():
  if t['net'] in USB|SD:check('Controlled USB/SD copper unchanged '+uid,tb.get(uid)==t)
 check('No new controlled-net tracks',not [tb[k] for k in added if tb[k]['net'] in USB|SD])
 check('No new vias',not [tb[k] for k in added if tb[k]['kind']=='PCB_VIA'])
 check('Only four redundant vias removed',{k for k in removed if ta[k]['kind']=='PCB_VIA'}=={'27cf15d6-6b51-4c7b-af63-cc1e9e2f2fa5','58317e7c-b1d9-4540-b3c8-19d30b2630b6','6c943c3b-966e-4ea5-bb5b-6ca9a9cd26b0','c66a5d02-a107-4a79-ac0d-77101dee484e'})
 uid=change['added_ground_bond']['uuid'];check('ESD short ground bond retained exactly',ta[uid]==tb[uid])
 for layer in [pcbnew.In1_Cu,pcbnew.In2_Cu]:
  via=next(t for t in after.GetTracks() if t.m_Uuid.AsString()==change['added_ground_bond']['ground_via_uuid']);check('ESD via contacts '+after.GetLayerName(layer),pour(after,layer).intersection(Point(pcbnew.ToMM(via.GetPosition())).buffer(.3)).area>.05)
 for prefix in ['USB main pair:','USB protection to R64/R65:']:
  zones=[z for z in after.Zones() if z.GetIsRuleArea() and z.GetZoneName().startswith(prefix)]
  check('Persistent pour-only rule '+prefix,len(zones)==1 and zones[0].GetDoNotAllowCopperPour() and not zones[0].GetDoNotAllowTracks() and not zones[0].GetDoNotAllowPads() and not zones[0].GetDoNotAllowVias())
  region=unary_union(polys(zones[0].Outline()));check('No filled GND pour in '+prefix,pour(after,pcbnew.F_Cu).intersection(region.buffer(-.001)).area<1e-7)
 check('Native and KiCad9 E7 identical',NEW.read_bytes()==(ROOT/'cad/native/controller-E7'/NEW.name).read_bytes())
 for path in (ROOT/'cad/native/controller-E7').glob('*.kicad_sch'):
  electrical=lambda p:[v for v in parse(p) if not(isinstance(v,list) and v and v[0]=='title_block')]
  check('Schematic electrical source preserved '+path.name,electrical(path)==electrical(path.parent.with_name('controller-E6')/path.name))
 for kind in ['native','kicad9-pcb']:
  for suffix in ['.kicad_dru','.kicad_pro']:
   old=ROOT/f'cad/{kind}/controller-E6/mic-controller{suffix}';check('Project/rules preserved '+kind+suffix,old.read_bytes()==(old.parent.with_name('controller-E7')/old.name).read_bytes())
 source=json.loads((REVIEW/'source-audit.json').read_text())
 for key in ['source_pad_net_mismatches','missing_source_footprints','source_footprint_id_mismatches','source_schematic_path_mismatches']:check('Source '+key,not source[key])
 drc=json.loads((REVIEW/'drc.json').read_text());check('Strict DRC zero violations and opens',not drc['violations'] and not drc['unconnected_items'])
 reference=json.loads((REVIEW/'reference-audit.json').read_text());check('No via drill/SMT copper or paste collision',not reference['via_drill_intersects_paste'] and not reference['via_drill_intersects_SMT_copper'])
 width=json.loads((REVIEW/'usb-width-reference.json').read_text());check('CAD and actual Gerber full-width USB references pass',width['passed'] and width['board_sha256']==digest(NEW))
 necks=json.loads((REVIEW/'neck-audit.json').read_text());check('No narrow copper joins',not necks['narrow_join_review'])
 cpl=json.loads((REVIEW/'placement-delta.json').read_text());check('Supplier-mapped CPL reflects F1/D1 translation and preserves all other placements',cpl['passed'])
 result=dict(board_sha256=digest(NEW),baseline_sha256=digest(OLD),project_sha256={p.name:digest(p) for p in NEW.parent.iterdir() if p.suffix in ['.kicad_pcb','.kicad_pro','.kicad_dru']},verification_script_sha256=digest(Path(__file__).resolve()),checks=checks,status='Source, full-width plane coverage and placement-delta checks passed; fresh supplier impedance/DFM review pending')
 (REVIEW/'independent-checks.json').write_text(json.dumps(result,indent=2)+'\n');print('Passed',len(checks),'independent checks')
if __name__=='__main__':main()
