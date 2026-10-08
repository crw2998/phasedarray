#!/usr/bin/env python3
"""Create E6 from preserved E5, trimming the USB launch pour with an explicit ESD ground bond."""
from pathlib import Path
import hashlib, json, shutil
import pcbnew
from shapely.geometry import box
ROOT=Path(__file__).resolve().parent.parent
BASE=ROOT/'cad/kicad9-pcb/controller-E5/mic-controller.kicad_pcb'
EXPECTED='374acf1254b576f6f9d265ec79d8045c388db4554f9bb5506a8d851df27e7aad'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    assert sha(BASE)==EXPECTED
    dests=[ROOT/'cad/native/controller-E6',ROOT/'cad/kicad9-pcb/controller-E6']
    assert all(not p.exists() for p in dests), 'Existing revision must not be overwritten'
    for dest in dests:
        dest.mkdir()
        for src in dest.with_name('controller-E5').iterdir():
            if src.is_file() and src.name not in ['export-comparison.json'] and src.suffix!='.kicad_prl':
                shutil.copyfile(src,dest/src.name)
        for sch in dest.glob('*.kicad_sch'):
            sch.write_text(sch.read_text().replace('(rev "E5")','(rev "E6")').replace('Controller E5 / module D1','Controller E6 / module D1'))
    b=pcbnew.LoadBoard(str(BASE))
    ground=next(p for f in b.GetFootprints() if f.GetReference()=='U1' for p in f.Pads() if p.GetNumber()=='2')
    via=next(t for t in b.GetTracks() if t.GetClass()=='PCB_VIA' and tuple(pcbnew.ToMM(t.GetPosition()))==(23.237,10.4))
    assert ground.GetNetname()==via.GetNetname()=='GND'
    bond=pcbnew.PCB_TRACK(b)
    bond.SetNetCode(ground.GetNetCode()); bond.SetLayer(pcbnew.F_Cu)
    bond.SetStart(ground.GetPosition()); bond.SetEnd(via.GetPosition()); bond.SetWidth(pcbnew.FromMM(.5))
    b.Add(bond)
    # Stop just beyond U1's GND pad edge (22.800 mm). Explicit pads,
    # tracks and vias remain allowed; the via retains its inner-plane connection.
    corridor=box(22.85,9.55-(.5+.18288/2),25.51,11.45+(.5+.18288/2))
    z=pcbnew.ZONE(b); z.SetLayer(pcbnew.F_Cu); z.SetIsRuleArea(True)
    z.SetZoneName('USB protection to R64/R65: no pour; retain explicit short U1 GND bond')
    z.SetDoNotAllowCopperPour(True)
    for fn in ['SetDoNotAllowTracks','SetDoNotAllowVias','SetDoNotAllowPads','SetDoNotAllowFootprints']:getattr(z,fn)(False)
    points=pcbnew.VECTOR_VECTOR2I()
    for x,y in list(corridor.exterior.coords)[:-1]:points.push_back(pcbnew.VECTOR2I(pcbnew.FromMM(x),pcbnew.FromMM(y)))
    z.AddPolygon(points); b.Add(z)
    for d in b.GetDrawings():
        if hasattr(d,'GetText') and d.GetText()=='NFC ARRAY E5':d.SetText('NFC ARRAY E6')
    b.BuildConnectivity(); assert pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    target=dests[1]/BASE.name; pcbnew.SaveBoard(str(target),b); shutil.copyfile(target,dests[0]/BASE.name)
    review=ROOT/'review/controller-E6'; review.mkdir()
    for name in ['impedance-template.xlsx','path-queries.json','supplier-response.txt']:shutil.copyfile(ROOT/'review/controller-E5'/name,review/name)
    report=json.loads((ROOT/'review/controller-E5/design-changes.json').read_text())
    report.update(revision='Controller E6 / unchanged microphone D1',baseline_board_sha256=EXPECTED,board_sha256=sha(target),
                  launch_pour_keepout_polygon_mm=list(corridor.exterior.coords),
                  added_ground_bond={'uuid':bond.m_Uuid.AsString(),'net':'GND','layer':'F.Cu','from':'U1.2','start_mm':pcbnew.ToMM(bond.GetStart()),'end_mm':pcbnew.ToMM(bond.GetEnd()),'width_mm':.5,'ground_via_uuid':via.m_Uuid.AsString()},
                  keepout_scope='Main E5 corridor retained; additional U1-to-resistor pour-only keepout. Explicit ESD ground bond, pads, vias and both inner reference planes retained.',
                  trace_centerlines_and_vias='All existing centerlines, widths and vias unchanged; one short 0.50 mm GND bond added',
                  trace_width_changes=[],inherited_width_revision='E5',
                  supplier_widths_status='Unchanged E5 proposed widths; fresh manufacturer calculation/acceptance required')
    (review/'design-changes.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'board':str(target),'sha256':sha(target),'ground_bond':report['added_ground_bond']}))
if __name__=='__main__':main()
