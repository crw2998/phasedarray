#!/usr/bin/env python3
"""Verify D2 copper from ordered Gerber images independently of CAD DRC.

Requires pcbnew, shapely, gerbonara. Does not modify CAD or manufacturing files.
"""
import hashlib
import json
from pathlib import Path
import sys
import zipfile
import pcbnew
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union
from gerbonara import GerberFile
from gerbonara.utils import MM
from gerbonara.graphic_primitives import ArcPoly
from audit_board import parse, children

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'review/microphone-production-2026-10-09/tools'))
import camgeo as cg

OLD = ROOT / 'cad/kicad9-pcb/module/mic-module.kicad_pcb'
NEW = ROOT / 'cad/kicad9-pcb/module-D2/mic-module.kicad_pcb'
FILES = ROOT / 'jlcpcb/module-D2/fabrication'
REVIEW = ROOT / 'review/module-D2'
checks = []

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def check(name, passed, detail=None):
    checks.append({'name': name, 'passed': bool(passed), 'detail': detail})
    assert passed, (name, detail)

def polygons(image):
    return [image] if image.geom_type == 'Polygon' else list(image.geoms)

class UF:
    def __init__(self): self.p = {}
    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]; x = self.p[x]
        return x
    def join(self, x, y): self.p[self.find(x)] = self.find(y)

def connectivity(objects, plated, compensation=0):
    # Etch compensation is an additional screen, not a prediction of new CAM.
    copper = {layer: cg.paint(objs).buffer(compensation) if compensation else cg.paint(objs)
              for layer, objs in objects.items()}
    islands = {layer: polygons(image) for layer, image in copper.items()}
    pads = [(layer, obj) for layer, objs in objects.items() for obj in objs
            if obj.kind == 'flash' and '.P' in obj.attrs and '.N' in obj.attrs]
    uf = UF()
    def touching(layer, geometry):
        return [i for i, shape in enumerate(islands[layer])
                if shape.intersection(geometry).area > 1e-9]
    for hole in plated:
        touches = [(layer, i) for layer in islands
                   for i in touching(layer, hole.geom.buffer(.12))]
        for node in touches[1:]: uf.join(touches[0], node)
    group_nets, net_groups, lost = {}, {}, []
    for layer, pad in pads:
        name = '.'.join(pad.attrs['.P'][:2])
        contact = pad.geom.buffer(-.02)
        if contact.is_empty: contact = pad.geom
        touched = touching(layer, contact)
        if not touched: lost.append(name); continue
        net = pad.attrs['.N'][0]
        if not net: continue  # intentional fiducials
        for island in touched:
            group = uf.find((layer, island))
            group_nets.setdefault(group, {}).setdefault(net, set()).add(name)
            net_groups.setdefault(net, set()).add(group)
    shorts = [{'nets': sorted(nets), 'pins': {n: sorted(p) for n, p in nets.items()}}
              for nets in group_nets.values() if len(nets) > 1]
    opens = {net: len(groups) for net, groups in net_groups.items() if len(groups) != 1}
    return {'shorts': shorts, 'open_nets': opens, 'pads_without_copper': lost,
            'net_count': len(net_groups), 'attributed_pad_count': len(pads),
            'island_counts': {k: len(v) for k, v in islands.items()},
            'radial_compensation_mm': compensation}

def gerbonara_image(path):
    # Independent reader, preserving clear/dark overpainting order.
    result = Polygon()
    for obj in GerberFile.open(path).objects:
        for primitive in obj.to_primitives(unit=MM):
            arc = primitive if isinstance(primitive, ArcPoly) else primitive.to_arc_poly()
            pts = arc.approximate_arcs(max_error=.0001).outline
            if len(pts) < 3: continue
            shape = Polygon(pts)
            if not shape.is_valid: shape = shape.buffer(0)
            result = result.union(shape) if primitive.polarity_dark else result.difference(shape)
    return result

def main():
    changes = json.loads((REVIEW / 'design-changes.json').read_text())
    check('D1 source preserved', sha(OLD) == changes['baseline_board_sha256'])
    check('D2 hash matches routing record', sha(NEW) == changes['board_sha256'])
    check('D2 native and KiCad PCB identical', NEW.read_bytes() ==
          (ROOT / 'cad/native/module-D2/mic-module.kicad_pcb').read_bytes())
    old_ast, new_ast = map(parse, [OLD, NEW])
    for key in ['footprint', 'layers', 'setup', 'general', 'net', 'gr_line', 'gr_arc',
                'gr_rect', 'gr_circle', 'gr_poly', 'gr_text', 'via']:
        check('Exact source geometry/settings preserved ' + key,
              children(old_ast, key) == children(new_ast, key))
    unfilled = lambda board: [[x for x in zone if not
                 (isinstance(x, list) and x and x[0] == 'filled_polygon')]
                 for zone in children(board, 'zone')]
    check('Zone outlines and fill settings preserved', unfilled(old_ast) == unfilled(new_ast))
    before, after = map(lambda p: pcbnew.LoadBoard(str(p)), [OLD, NEW])
    fps = lambda b: {f.GetReference(): f for f in b.GetFootprints()}
    a, b = fps(before), fps(after)
    check('Footprint inventory preserved', a.keys() == b.keys())
    for ref, old in a.items():
        new = b[ref]
        check('Placement preserved ' + ref, old.GetPosition() == new.GetPosition()
              and abs((old.GetOrientationDegrees()-new.GetOrientationDegrees()) % 360) < 1e-9)
        pads = lambda f: sorted((p.GetNumber(), p.GetNetname(), tuple(pcbnew.ToMM(p.GetPosition())),
                                 tuple(pcbnew.ToMM(p.GetSize())), tuple(pcbnew.ToMM(p.GetDrillSize())),
                                 p.GetShape(), p.GetAttribute()) for p in f.Pads())
        check('Pad geometry and nets preserved ' + ref, pads(old) == pads(new))
    tracks = lambda board: {t.m_Uuid.AsString(): (t.GetClass(), t.GetNetname(), t.GetLayer(),
                 tuple(pcbnew.ToMM(t.GetStart())), tuple(pcbnew.ToMM(t.GetEnd()))) for t in board.GetTracks()}
    ta, tb = tracks(before), tracks(after)
    check('No tracks or vias deleted', ta.keys() <= tb.keys())
    check('Only declared LR segments edited', {k for k in ta if ta[k] != tb[k]} ==
          {v['before']['uuid'] for v in changes['changed_tracks']})
    check('Only declared LR segments added', tb.keys()-ta.keys() ==
          {v['uuid'] for v in changes['added_tracks']})
    for kind in ['native', 'kicad9-pcb']:
        for suffix in ['.kicad_pro', '.kicad_dru']:
            check('Rules preserved ' + kind + suffix,
                  (ROOT/f'cad/{kind}/module/mic-module{suffix}').read_bytes() ==
                  (ROOT/f'cad/{kind}/module-D2/mic-module{suffix}').read_bytes())
    check('Schematic unchanged', (ROOT/'cad/native/module/mic-module.kicad_sch').read_bytes() ==
          (ROOT/'cad/native/module-D2/mic-module.kicad_sch').read_bytes())
    drc = json.loads((REVIEW / 'drc.json').read_text())
    check('Official strict DRC clean', not drc['violations'] and not drc['unconnected_items'])
    poly = json.loads((REVIEW / 'polygon-ring-drc.json').read_text())
    electrical = [v for v in poly['violations'] if v['type'] not in
                  ['lib_footprint_issues', 'lib_footprint_mismatch']]
    check('Full-width polygon ring DRC has no electrical/mechanical violations',
          not electrical and not poly['unconnected_items'],
          {'library_only_warnings': [v['type'] for v in poly['violations']]})
    check('Diagnostic warning is only the deliberately altered MK1 library footprint',
          len(poly['violations']) == 1 and poly['violations'][0]['type'] == 'lib_footprint_mismatch'
          and poly['violations'][0]['items'][0]['description'] == 'Footprint MK1')
    objects = {layer: cg.read_gerber(FILES / f'mic-module-{layer}.{ext}')[0]
               for layer, ext in [('F_Cu', 'gtl'), ('B_Cu', 'gbl')]}
    plated = cg.read_excellon(FILES / 'mic-module-PTH.drl')
    results = {}
    for compensation in [0, .0075]:
        audit = connectivity(objects, plated, compensation)
        results[str(compensation)] = audit
        check('Gerber copper connectivity ' + str(compensation),
              not audit['shorts'] and not audit['open_nets'] and not audit['pads_without_copper']
              and audit['net_count'] == 7, audit)
    top = objects['F_Cu']
    ring = next(o for o in top if o.attrs.get('.P') == ('MK1', '5'))
    lr = cg.paint([o for o in top if o.attrs.get('.N') == ('Net-(J1-LR)',)])
    gap = lr.distance(ring.geom)
    check('All LR copper to ring gap at least 0.24 mm', gap >= .24, gap)
    track = cg.paint([o for o in top if o.attrs.get('.N') == ('Net-(J1-LR)',)
                      and '.P' not in o.attrs])
    track_gap = track.distance(ring.geom)
    check('LR track to ring gap at least 0.29 mm', track_gap >= .29, track_gap)
    copper = cg.paint(top)
    reader = gerbonara_image(FILES / 'mic-module-F_Cu.gtl')
    check('Independent Gerber readers agree within 0.2 um',
          copper.difference(reader.buffer(.0002)).area < 1e-8
          and reader.difference(copper.buffer(.0002)).area < 1e-8)
    # Confirm the independent reader also sees the physical separation at pad 4.
    reader_islands = polygons(reader)
    on_island = lambda xy: next(i for i, shape in enumerate(reader_islands) if shape.covers(Point(xy)))
    check('Second reader separates MK1 LR and ground copper',
          on_island((13.2, -23.85)) != on_island((14.68, -22.19)))
    layer_delta = []
    with zipfile.ZipFile(ROOT/'jlcpcb/E4-D1/module/jlc-gerbers.zip') as original:
        scratch = REVIEW / 'd1-baseline-export'; scratch.mkdir(exist_ok=True)
        for name in original.namelist():
            if name.endswith('.gbrjob'): continue
            oldpath = scratch / name; oldpath.write_bytes(original.read(name))
            newpath = FILES / name.replace('mic-module-D1-', 'mic-module-')
            if oldpath.suffix == '.drl':
                oldobjs = cg.read_excellon(oldpath); newobjs = cg.read_excellon(newpath)
                xy = lambda objs: sorted((o.kind, o.pos, o.geom.wkb_hex) for o in objs)
                equal = xy(oldobjs) == xy(newobjs); area = 0 if equal else None
            else:
                oldgeom = cg.paint(cg.read_gerber(oldpath)[0]); newgeom = cg.paint(cg.read_gerber(newpath)[0])
                area = oldgeom.symmetric_difference(newgeom).area
                equal = area < 1e-10
            layer_delta.append({'layer': name, 'geometry_identical': equal, 'symdiff_mm2': area})
            if name.endswith('F_Cu.gtl'): check('Top copper changed', not equal)
            else: check('Unaffected production layer preserved ' + name, equal, area)
        baseline = {layer: cg.read_gerber(scratch/f'mic-module-D1-{layer}.{ext}')[0]
                    for layer, ext in [('F_Cu','gtl'),('B_Cu','gbl')]}
        control = connectivity(baseline, cg.read_excellon(scratch/'mic-module-D1-PTH.drl'))
        check('Regression control detects D1 LR/GND short', any(s['nets'] == ['GND','Net-(J1-LR)']
                                                                 for s in control['shorts']), control)
    result = {'board_sha256': sha(NEW), 'all_checks_passed': all(c['passed'] for c in checks),
              'checks': checks, 'connectivity': results, 'lr_ring_gap_mm': gap,
              'lr_track_ring_gap_mm': track_gap,
              'production_layer_comparison': layer_delta,
              'limits': 'Future supplier CAM, placement and MEMS process acceptance still require review.'}
    (REVIEW/'independent-checks.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps({'checks_passed': len(checks), 'lr_ring_gap_mm': gap,
                      'lr_track_ring_gap_mm': track_gap,
                      'connectivity': results, 'layers': layer_delta}, indent=2))

if __name__ == '__main__': main()
