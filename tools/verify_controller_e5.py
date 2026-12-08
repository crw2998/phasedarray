#!/usr/bin/env python3
"""Independent E4-to-E5 geometry, preservation and poured-copper checks."""
from pathlib import Path
import hashlib
import json
import math
import pcbnew
from shapely.geometry import Polygon
from shapely.ops import unary_union
from audit_board import parse, children, normalized, snapshot
from revise_controller_e5 import USB, SD, EXPECTED

ROOT = Path(__file__).resolve().parent.parent
REVIEW = ROOT / 'review/controller-E5'
OLD = ROOT / 'cad/kicad9-pcb/controller-E4/mic-controller.kicad_pcb'
NEW = ROOT / 'cad/kicad9-pcb/controller-E5/mic-controller.kicad_pcb'
checks = []

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def check(name, condition, detail=None):
    checks.append({'name': name, 'passed': bool(condition), 'detail': detail})
    assert condition, name

def entries(tree, key):
    names = {n[1]: n[2] for n in children(tree, 'net')}
    return sorted(json.dumps(normalized(x, names)) for x in children(tree, key))

def polys(shape):
    def contour(c):
        return [(c.CPoint(i).x/1e6, c.CPoint(i).y/1e6) for i in range(c.PointCount())]
    result = []
    for i in range(shape.OutlineCount()):
        poly = Polygon(contour(shape.COutline(i)),
                       [contour(shape.CHole(i,j)) for j in range(shape.HoleCount(i))])
        result.append(poly if poly.is_valid else poly.buffer(0))
    return result

def pour(board, layer):
    return unary_union([p for z in board.Zones()
                        if not z.GetIsRuleArea() and z.GetNetname() == 'GND' and z.IsOnLayer(layer)
                        for p in polys(z.GetFilledPolysList(layer))])

def main():
    check('Cancelled E4 board preserved', digest(OLD) == EXPECTED)
    check('Microphone board preserved', digest(ROOT/'cad/kicad9-pcb/module/mic-module.kicad_pcb') ==
          'c93cde10f9fc0dfc9647c74d383bb54ede736c36f1c77c758b87a24aac60e962')
    old, new = parse(OLD), parse(NEW)
    a, b = snapshot(old), snapshot(new)
    check('All pad-to-net assignments unchanged', a['pads'] == b['pads'])
    check('All component positions and rotations unchanged', a['placements'] == b['placements'])
    for key in ['footprint','via','arc','gr_line','gr_arc','gr_rect','gr_circle','gr_poly']:
        check(key+' geometry unchanged', entries(old,key) == entries(new,key))
    check('Stackup and layer assignments unchanged', children(old,'setup')[0][1] == children(new,'setup')[0][1]
          and children(old,'layers') == children(new,'layers'))
    before = pcbnew.LoadBoard(str(OLD)); after = pcbnew.LoadBoard(str(NEW))
    tracks = {t.m_Uuid.AsString():t for t in before.GetTracks()}
    changes = []
    for t in after.GetTracks():
        previous = tracks[t.m_Uuid.AsString()]
        if t.GetClass() != 'PCB_TRACK':
            continue
        check('Track centerline preserved '+t.m_Uuid.AsString(), t.GetStart()==previous.GetStart()
              and t.GetEnd()==previous.GetEnd() and t.GetLayer()==previous.GetLayer()
              and t.GetNetname()==previous.GetNetname())
        if t.GetNetname() in USB | SD:
            expected = .1524 if t.GetNetname() in SD else (.18288 if t.GetLayer()==pcbnew.F_Cu else .17526)
            check('Controlled trace width '+t.m_Uuid.AsString(), t.GetWidth()==pcbnew.FromMM(expected))
            changes.append(t.m_Uuid.AsString())
        else:
            check('Other track width preserved '+t.m_Uuid.AsString(), t.GetWidth()==previous.GetWidth())
    check('Track/via counts unchanged', len(tracks)==len(list(after.GetTracks())))
    check('Exactly the recorded controlled traces changed', set(changes)==
          {c['uuid'] for c in json.loads((REVIEW/'design-changes.json').read_text())['trace_width_changes']})
    for layer in [pcbnew.In1_Cu,pcbnew.In2_Cu]:
        delta = pour(before,layer).symmetric_difference(pour(after,layer)).area
        check('Internal GND pour unchanged '+after.GetLayerName(layer), delta<1e-7, {'difference_mm2':delta})
    zones = [z for z in after.Zones() if z.GetIsRuleArea() and z.GetZoneName().startswith('USB main pair:')]
    check('Exactly one persistent USB pour-only keepout',len(zones)==1 and zones[0].GetDoNotAllowCopperPour()
          and not zones[0].GetDoNotAllowTracks() and not zones[0].GetDoNotAllowPads()
          and not zones[0].GetDoNotAllowVias() and zones[0].GetLayer()==pcbnew.F_Cu)
    corridor = unary_union(polys(zones[0].Outline()))
    residual = pour(after,pcbnew.F_Cu).intersection(corridor.buffer(-.001)).area
    removed = pour(before,pcbnew.F_Cu).intersection(corridor).area
    check('USB corridor contains zero filled GND copper',residual<1e-7,
          {'residual_mm2':residual,'previous_pour_mm2':removed})
    check('Native and KiCad9 E5 copies identical',NEW.read_bytes()==
          (ROOT/'cad/native/controller-E5/mic-controller.kicad_pcb').read_bytes())
    source = json.loads((REVIEW/'source-audit.json').read_text())
    for key in ['source_pad_net_mismatches','missing_source_footprints','source_footprint_id_mismatches',
                'source_schematic_path_mismatches']:
        check('Source check '+key,not source[key])
    for path in (ROOT/'cad/native/controller-E5').glob('*.kicad_sch'):
        original = parse(path.parent.with_name('controller-E4')/path.name)
        revised = parse(path)
        without_title = lambda s:[x for x in s if not(isinstance(x,list) and x and x[0]=='title_block')]
        check('Schematic electrical source preserved '+path.name,without_title(original)==without_title(revised))
    drc=json.loads((REVIEW/'drc.json').read_text())
    check('Official strict DRC',not drc['violations'] and not drc['unconnected_items'])
    reference=json.loads((REVIEW/'reference-audit.json').read_text())
    check('No via drills intersect SMT copper or paste',not reference['via_drill_intersects_paste']
          and not reference['via_drill_intersects_SMT_copper'])
    check('No new reference gaps',
          pour(before,pcbnew.In1_Cu).equals(pour(after,pcbnew.In1_Cu)) and
          pour(before,pcbnew.In2_Cu).equals(pour(after,pcbnew.In2_Cu)),
          'Existing via antipads/launch discontinuities retained; not a field-solver signoff.')
    main_gaps=[v for v in reference['signal_reference_gaps'] if v['net'] in
               {'/ESP32-S3 MCU/USB_DP','/ESP32-S3 MCU/USB_DN'}]
    check('Main post-resistor USB run has continuous internal GND centerline coverage',not main_gaps)
    result={'board_sha256':digest(NEW),'baseline_sha256':EXPECTED,
            'project_sha256':{p.name:digest(p) for p in NEW.parent.iterdir()
                              if p.suffix in ['.kicad_pcb','.kicad_pro','.kicad_dru']},
            'verification_script_sha256':digest(Path(__file__).resolve()),'checks':checks,
            'status':'Geometry checks passed; JLCPCB impedance recalculation and final production review pending'}
    (REVIEW/'independent-checks.json').write_text(json.dumps(result,indent=2)+'\n')
    print('Passed',len(checks),'independent checks; main USB corridor GND pour removed:',round(removed,4),'mm2')

if __name__=='__main__':
    main()
