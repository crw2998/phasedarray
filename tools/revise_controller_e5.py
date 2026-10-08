#!/usr/bin/env python3
"""Create E5 from the frozen E4 board; never overwrite the cancelled release.

Run from the repository with official KiCad 9 pcbnew and Shapely installed.
This applies JLCPCB's proposed widths, retains all signal centerlines and vias,
and removes poured top copper across the main post-resistor USB corridor.
Final controlled-impedance acceptance still requires JLCPCB recalculation.
"""
from pathlib import Path
import hashlib
import json
import shutil
import pcbnew
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / 'cad/kicad9-pcb/controller-E4/mic-controller.kicad_pcb'
EXPECTED = '307445ee63ec15c6af99dbdbbd2c1143b541a5fb2a2964308d9126058bc689b1'
REVIEW = ROOT / 'review/controller-E5'
USB = {'/ESP32-S3 MCU/USB_DP', '/ESP32-S3 MCU/USB_DN',
       '/USB power/USB_CONN_DP', '/USB power/USB_CONN_DN'}
SD = {f'/ESP32-S3 MCU/SD_{n}' for n in ('D0', 'D1', 'D2', 'D3', 'CMD', 'CLK')}
SD.add('Net-(J12-CLK)')

def update_project_files(dest):
    """Make future routing enforce the revised widths and offer matching presets."""
    pro = dest / 'mic-controller.kicad_pro'
    settings = json.loads(pro.read_text())
    settings['board']['design_settings']['track_widths'] = [.1524, .17526, .18288, .2, .3, .4, .6, .8]
    pro.write_text(json.dumps(settings, indent=2) + '\n')
    dru = dest / 'mic-controller.kicad_dru'
    def condition(nets):
        return "A.Type == 'Track' && (" + ' || '.join("A.NetName == '" + n + "'" for n in sorted(nets)) + ')'
    rules = '\n# E5 proposed controlled widths; change only after impedance review.\n'
    for name,nets,layer,width in [('SD 50 ohm',SD,None,.1524),('USB top 90 ohm',USB,'F.Cu',.18288),('USB bottom 90 ohm',USB,'B.Cu',.17526)]:
        rules += '(rule "E5 '+name+' width"\n'
        if layer:
            rules += '  (layer "'+layer+'")\n'
        rules += '  (condition "'+condition(nets)+'")\n'
        rules += f'  (constraint track_width (min {width-.001:.5f}mm) (max {width+.001:.5f}mm)))\n'
    dru.write_text(dru.read_text() + rules)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    assert sha(BASE) == EXPECTED, 'Wrong E4 baseline'
    destinations = [ROOT / 'cad/native/controller-E5', ROOT / 'cad/kicad9-pcb/controller-E5']
    assert all(not p.exists() for p in destinations), 'Refuse overwriting an existing revision'
    for dest in destinations:
        shutil.copytree(dest.with_name('controller-E4'), dest)
        for sch in dest.glob('*.kicad_sch'):
            text = sch.read_text().replace('(rev "E4")', '(rev "E5")')
            text = text.replace('(date "2026-09-30")', '(date "2026-10-08")')
            text = text.replace('Controller E4 / module D1', 'Controller E5 / module D1')
            sch.write_text(text)
        update_project_files(dest)
    REVIEW.mkdir(parents=True, exist_ok=True)
    board = pcbnew.LoadBoard(str(BASE))
    changes = []
    for track in board.GetTracks():
        if track.GetClass() != 'PCB_TRACK' or track.GetNetname() not in USB | SD:
            continue
        width = .1524 if track.GetNetname() in SD else (.18288 if track.GetLayer() == pcbnew.F_Cu else .17526)
        assert track.GetLayer() in (pcbnew.F_Cu, pcbnew.B_Cu)
        changes.append({'uuid': track.m_Uuid.AsString(), 'net': track.GetNetname(),
                        'layer': board.GetLayerName(track.GetLayer()),
                        'start_mm': pcbnew.ToMM(track.GetStart()), 'end_mm': pcbnew.ToMM(track.GetEnd()),
                        'old_width_mm': pcbnew.ToMM(track.GetWidth()), 'new_width_mm': width})
        track.SetWidth(pcbnew.FromMM(width))
    assert changes
    # Both post-resistor lines, including their horizontal launches; buffer is
    # 0.50 mm from the outside copper edges. Pads/tracks/vias are permitted.
    corridor = Polygon([(25.51, 9.55), (26.25, 9.55), (34.68, 17.98), (36.25, 17.98),
                        (36.25, 19.25), (34.153949, 19.25), (26.353949, 11.45), (25.51, 11.45)])
    corridor = corridor.buffer(.5 + .18288 / 2, join_style=2)
    assert corridor.is_valid and corridor.geom_type == 'Polygon'
    zone = pcbnew.ZONE(board)
    zone.SetLayer(pcbnew.F_Cu)
    zone.SetIsRuleArea(True)
    zone.SetZoneName('USB main pair: no poured copper between or within 0.50 mm outside')
    zone.SetDoNotAllowCopperPour(True)
    zone.SetDoNotAllowTracks(False)
    zone.SetDoNotAllowVias(False)
    zone.SetDoNotAllowPads(False)
    zone.SetDoNotAllowFootprints(False)
    points = pcbnew.VECTOR_VECTOR2I()
    for x, y in list(corridor.exterior.coords)[:-1]:
        points.push_back(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
    zone.AddPolygon(points)
    board.Add(zone)
    for drawing in board.GetDrawings():
        if hasattr(drawing, 'GetText') and drawing.GetText() == 'NFC ARRAY E4':
            drawing.SetText('NFC ARRAY E5')
    board.BuildConnectivity()
    filler = pcbnew.ZONE_FILLER(board)
    assert filler.Fill(board.Zones()), 'Zone fill failed'
    target = destinations[1] / BASE.name
    pcbnew.SaveBoard(str(target), board)
    shutil.copyfile(target, destinations[0] / BASE.name)
    report = {
        'revision': 'Controller E5 / unchanged microphone D1',
        'baseline_board_sha256': EXPECTED, 'board_sha256': sha(target),
        'supplier_widths_status': 'Applied as proposed; fresh manufacturer calculation/acceptance required',
        'trace_centerlines_and_vias': 'Unchanged',
        'main_top_usb_normal_center_pitch_mm': 1.27,
        'main_top_usb_edge_gap_mm': 1.27 - .18288,
        'main_bottom_usb_normal_center_pitch_mm': .8 / 2**.5,
        'main_bottom_usb_edge_gap_mm': .8 / 2**.5 - .17526,
        'spacing_note': 'Narrowing alone gives 42.8 mil top / 15.37108 mil bottom, within 0.03 / 0.00108 mil of supplier proposal. No sub-micron centerline edits; report actual geometry for fresh calculation.',
        'top_copper_pour_keepout_polygon_mm': list(corridor.exterior.coords),
        'keepout_scope': 'F.Cu pours only; copper pads, explicit traces, vias and both internal GND planes retained. Short protection/connector launches remain separate transitions.',
        'trace_width_changes': changes,
    }
    (REVIEW / 'design-changes.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'board': str(target), 'sha256': sha(target), 'tracks_changed': len(changes)}))

if __name__ == '__main__':
    main()
