#!/usr/bin/env python3
"""Independent E5-to-E6 preservation, clearance and ESD-ground-bond checks."""
from pathlib import Path
import hashlib,json,math
import pcbnew
from shapely.geometry import Point,LineString
from audit_board import parse,children,normalized,snapshot
from verify_controller_e5 import pour,polys,entries
from revise_controller_e5 import USB,SD
ROOT=Path(__file__).resolve().parent.parent
REVIEW=ROOT/'review/controller-E6'
OLD=ROOT/'cad/kicad9-pcb/controller-E5/mic-controller.kicad_pcb'
NEW=ROOT/'cad/kicad9-pcb/controller-E6/mic-controller.kicad_pcb'
checks=[]
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check(name,condition,detail=None):
    checks.append(dict(name=name,passed=bool(condition),detail=detail));assert condition,name

def main():
    change=json.loads((REVIEW/'design-changes.json').read_text())
    check('Preserved E5 snapshot',digest(OLD)=='374acf1254b576f6f9d265ec79d8045c388db4554f9bb5506a8d851df27e7aad')
    check('New CAD matches recorded snapshot',digest(NEW)==change['board_sha256'])
    check('Microphone D1 preserved',digest(ROOT/'cad/kicad9-pcb/module/mic-module.kicad_pcb')=='c93cde10f9fc0dfc9647c74d383bb54ede736c36f1c77c758b87a24aac60e962')
    a,b=map(parse,[OLD,NEW]);sa,sb=map(snapshot,[a,b])
    check('All pad assignments preserved',sa['pads']==sb['pads'])
    check('All component placements preserved',sa['placements']==sb['placements'])
    for key in ['footprint','via','arc','gr_line','gr_arc','gr_rect','gr_circle','gr_poly']:
        check(key+' geometry preserved',entries(a,key)==entries(b,key))
    check('Stackup preserved',children(a,'setup')[0][1]==children(b,'setup')[0][1] and children(a,'layers')==children(b,'layers'))
    before,after=map(lambda p:pcbnew.LoadBoard(str(p)),[OLD,NEW])
    tracks={t.m_Uuid.AsString():t for t in before.GetTracks()}
    added=[]
    for t in after.GetTracks():
        uid=t.m_Uuid.AsString()
        if uid not in tracks:added.append(t);continue
        old=tracks[uid]
        if t.GetClass()=='PCB_VIA':continue  # via geometry compared independently above
        check('Existing track geometry preserved '+uid,t.GetStart()==old.GetStart() and t.GetEnd()==old.GetEnd() and t.GetWidth()==old.GetWidth() and t.GetLayer()==old.GetLayer() and t.GetNetname()==old.GetNetname())
        if t.GetClass()=='PCB_TRACK' and t.GetNetname() in USB|SD:
            width=.1524 if t.GetNetname() in SD else .18288 if t.GetLayer()==pcbnew.F_Cu else .17526
            check('Controlled trace width '+uid,t.GetWidth()==pcbnew.FromMM(width))
    check('All old tracks retained and exactly one GND bond added',len(list(after.GetTracks()))==len(tracks)+1 and len(added)==1)
    bond=added[0];record=change['added_ground_bond']
    check('Added track is recorded 0.50 mm F.Cu GND bond',bond.m_Uuid.AsString()==record['uuid'] and bond.GetNetname()=='GND' and bond.GetLayer()==pcbnew.F_Cu and bond.GetWidth()==pcbnew.FromMM(.5))
    pad=next(p for f in after.GetFootprints() if f.GetReference()=='U1' for p in f.Pads() if p.GetNumber()=='2')
    via=next(t for t in after.GetTracks() if t.m_Uuid.AsString()==record['ground_via_uuid'])
    check('Direct pad-center to via-center GND bond',bond.GetStart()==pad.GetPosition() and bond.GetEnd()==via.GetPosition() and via.GetNetname()==pad.GetNetname()=='GND')
    length=math.dist(pcbnew.ToMM(bond.GetStart()),pcbnew.ToMM(bond.GetEnd()))
    check('ESD bond shorter than 1.11 mm',length<1.11,{'length_mm':length,'width_mm':.5})
    for layer in [pcbnew.In1_Cu,pcbnew.In2_Cu,pcbnew.B_Cu]:
        delta=pour(before,layer).symmetric_difference(pour(after,layer)).area
        check('GND pour unchanged '+after.GetLayerName(layer),delta<1e-7,{'difference_mm2':delta})
    for layer in [pcbnew.In1_Cu,pcbnew.In2_Cu]:
        # Require this GND via to land in connected filled copper, not merely
        # retain its name and coordinate. DRC checks the full board connectivity.
        check('ESD via contacts '+after.GetLayerName(layer)+' GND',pour(after,layer).intersection(Point(pcbnew.ToMM(via.GetPosition())).buffer(.3)).area>.05)
    for prefix in ['USB main pair:','USB protection to R64/R65:']:
        zones=[z for z in after.Zones() if z.GetIsRuleArea() and z.GetZoneName().startswith(prefix)]
        check('Exactly one pour-only rule '+prefix,len(zones)==1 and zones[0].GetDoNotAllowCopperPour() and not zones[0].GetDoNotAllowTracks() and not zones[0].GetDoNotAllowPads() and not zones[0].GetDoNotAllowVias() and zones[0].GetLayer()==pcbnew.F_Cu)
        from shapely.ops import unary_union
        region=unary_union(polys(zones[0].Outline()))
        residual=pour(after,pcbnew.F_Cu).intersection(region.buffer(-.001)).area
        check('No filled GND pour in '+prefix,residual<1e-7,{'residual_mm2':residual,'removed_since_E5_mm2':pour(before,pcbnew.F_Cu).intersection(region).area})
    check('Native and KiCad9 E6 boards identical',NEW.read_bytes()==(ROOT/'cad/native/controller-E6/mic-controller.kicad_pcb').read_bytes())
    for path in (ROOT/'cad/native/controller-E6').glob('*.kicad_sch'):
        def electrical(p):return [x for x in parse(p) if not(isinstance(x,list) and x and x[0]=='title_block')]
        check('Schematic electrical source preserved '+path.name,electrical(path)==electrical(path.parent.with_name('controller-E5')/path.name))
    for kind in ['native','kicad9-pcb']:
        for suffix in ['.kicad_dru','.kicad_pro']:
            old=ROOT/f'cad/{kind}/controller-E5/mic-controller{suffix}';new=old.parent.with_name('controller-E6')/old.name
            check('Project/rules preserved '+kind+suffix,old.read_bytes()==new.read_bytes())
    source=json.loads((REVIEW/'source-audit.json').read_text())
    for key in ['source_pad_net_mismatches','missing_source_footprints','source_footprint_id_mismatches','source_schematic_path_mismatches']:
        check('Source '+key,not source[key])
    drc=json.loads((REVIEW/'drc.json').read_text());check('Strict DRC zero violations and opens',not drc['violations'] and not drc['unconnected_items'])
    reference=json.loads((REVIEW/'reference-audit.json').read_text())
    check('No drill/SMT copper or paste collision',not reference['via_drill_intersects_paste'] and not reference['via_drill_intersects_SMT_copper'])
    check('Main post-resistor USB internal reference coverage',not [g for g in reference['signal_reference_gaps'] if g['net'] in {'/ESP32-S3 MCU/USB_DP','/ESP32-S3 MCU/USB_DN'}])
    result=dict(board_sha256=digest(NEW),baseline_sha256=digest(OLD),project_sha256={p.name:digest(p) for p in NEW.parent.iterdir() if p.suffix in ['.kicad_pcb','.kicad_pro','.kicad_dru']},verification_script_sha256=digest(Path(__file__).resolve()),checks=checks,status='Geometry and ESD ground continuity checks passed; fresh supplier impedance/DFM review pending')
    (REVIEW/'independent-checks.json').write_text(json.dumps(result,indent=2)+'\n');print('Passed',len(checks),'checks; GND bond length',length)
if __name__=='__main__':main()
