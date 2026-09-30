#!/usr/bin/env python3
"""Inventory exposed test contacts and their local ground/target distances.

This is a geometric screen on a KiCad 9 check copy, not a capacitance model or
proof that a probe body fits. Native source/export/net checks are separate.
Usage: audit_probe_contacts.py BOARD controller|module
"""
import json
import math
import sys
from pathlib import Path
import pcbnew
sys.path.insert(0, str(Path(__file__).resolve().parent/'pythonlib'))
from shapely.geometry import MultiPoint, Point


def xy(p):
    return [p.x / 1e6, p.y / 1e6]


def distance(a, b):
    return math.dist(a, b)


b = pcbnew.LoadBoard(sys.argv[1])
kind = sys.argv[2]
fps = {f.GetReference(): f for f in b.GetFootprints()}
pads = {f'{f.GetReference()}.{p.GetNumber()}': p for f in fps.values() for p in f.Pads()}
contacts = []
for f in fps.values():
    if not f.GetReference().startswith('TP'):
        continue
    for p in f.Pads():
        if not (p.IsOnLayer(pcbnew.F_Cu) and p.IsOnLayer(pcbnew.F_Mask)):
            continue
        contacts.append({'ref': f.GetReference(), 'pad': p.GetNumber(), 'value': f.GetValue(),
                         'net': p.GetNetname(), 'at_mm': xy(p.GetPosition()),
                         'size_mm': xy(p.GetSize()), 'has_paste': p.IsOnLayer(pcbnew.F_Paste),
                         'drill_mm': xy(p.GetDrillSize())})
grounds = [c for c in contacts if c['net'] == 'GND']
for c in contacts:
    if c['net'] == 'GND':
        continue
    near = min(grounds, key=lambda g: distance(c['at_mm'], g['at_mm'])) if grounds else None
    c['nearest_ground_contact'] = None if near is None else f"{near['ref']}.{near['pad']}"
    c['ground_distance_mm'] = None if near is None else distance(c['at_mm'], near['at_mm'])

# F.Fab body drawings screen pads hidden by assembled packages. This is a
# conservative convex-hull approximation, followed by visual/3D access review.
bodies = []
for f in fps.values():
    if f.GetLayer() != pcbnew.F_Cu or f.GetReference().startswith(('TP','FID','H')):
        continue
    points = []
    for g in f.GraphicalItems():
        if g.GetLayer() != pcbnew.F_Fab or not isinstance(g, pcbnew.PCB_SHAPE):
            continue
        if g.GetShape() == pcbnew.SHAPE_T_RECT:
            a, z = xy(g.GetStart()), xy(g.GetEnd())
            points += [a,z,[a[0],z[1]],[z[0],a[1]]]
        elif g.GetShape() == pcbnew.SHAPE_T_SEGMENT:
            points += [xy(g.GetStart()), xy(g.GetEnd())]
    if len(points) >= 3:
        body = MultiPoint(points).convex_hull
        if body.area > .01:
            bodies.append((f.GetReference(), body))
for c in contacts:
    point = Point(c['at_mm'])
    radius = min(c['size_mm'])/2
    if bodies:
        ref, body = min(bodies, key=lambda pair: point.distance(pair[1]))
        c['nearest_component_body'] = ref
        c['centre_to_body_mm'] = point.distance(body)
        c['pad_edge_to_body_screen_mm'] = point.distance(body)-radius
        c['pad_intersects_body_screen'] = point.buffer(radius).intersects(body)

if kind == 'controller':
    targets = [('source_clock', 'U5.18'), ('far_clock_left', 'U35.2'), ('far_clock_right', 'U39.2'),
               ('raw_pair1', 'U40.3'), ('raw_pair2', 'U41.3'),
               ('raw_pair3', 'U42.3'), ('raw_pair4', 'U43.3'),
               ('receiver_D0', 'U5.5'), ('receiver_D1', 'U5.6'),
               ('receiver_D2', 'U5.7'), ('receiver_D3', 'U5.8'),
               ('ESP_3V3', 'U5.2'), ('SD_3V3', 'J12.4'), ('LDO_1V8', 'U31.5')]
else:
    targets = [('mic_clock', 'MK1.3'), ('mic_data', 'MK1.1'),
               ('data_mic_side', 'R2.1'), ('data_cable_side', 'R2.2'), ('mic_1V8', 'MK1.2')]
coverage = []
for name, key in targets:
    p = pads[key]
    possible = [c for c in contacts if c['net'] == p.GetNetname()]
    # The unpopulated raw-DATA pull resistor lands are useful existing contacts.
    if name.startswith('raw_pair'):
        r = f"R{66 + int(name[-1])}"
        for pin in ['1', '2']:
            q = pads[f'{r}.{pin}']
            if pin == '1' and q.GetNetname() == p.GetNetname():
                g = pads[f'{r}.2']
                possible.append({'ref': r, 'pad': pin, 'net': q.GetNetname(), 'at_mm': xy(q.GetPosition()),
                                 'value': 'DNP pull land; leave unpopulated for probing',
                                 'nearest_ground_contact': f'{r}.2',
                                 'ground_distance_mm': distance(xy(q.GetPosition()), xy(g.GetPosition()))})
    if kind == 'module' and name == 'data_cable_side':
        q = pads['R2.2']
        if q.IsOnLayer(pcbnew.F_Cu) and q.IsOnLayer(pcbnew.F_Mask):
            g = min(grounds, key=lambda c: distance(c['at_mm'], xy(q.GetPosition())))
            possible.append({'ref':'R2', 'pad':'2', 'net':q.GetNetname(), 'at_mm':xy(q.GetPosition()),
                             'value':'Populated resistor cable-side land; fine tip or solder-in lead',
                             'nearest_ground_contact':f"{g['ref']}.{g['pad']}",
                             'ground_distance_mm':distance(xy(q.GetPosition()),g['at_mm'])})
    near = min(possible, key=lambda c: distance(c['at_mm'], xy(p.GetPosition()))) if possible else None
    coverage.append({'measurement': name, 'target': key, 'net': p.GetNetname(),
                     'target_at_mm': xy(p.GetPosition()), 'nearest_contact': near,
                     'target_contact_distance_mm': None if near is None else distance(near['at_mm'], xy(p.GetPosition()))})

print(json.dumps({'board': sys.argv[1], 'kind': kind, 'contacts': contacts,
                  'measurement_coverage': coverage,
                  'signals_with_ground_farther_than_3mm': [f"{c['ref']}.{c['pad']}" for c in contacts
                      if c['net'] != 'GND' and (c['ground_distance_mm'] is None or c['ground_distance_mm'] > 3.00001)],
                  'contacts_overlapping_component_body_screen': [f"{c['ref']}.{c['pad']}" for c in contacts
                      if c.get('pad_intersects_body_screen')],
                  'notes': ['Target distances are Euclidean, not copper propagation lengths.',
                            'F.Fab convex hulls screen package overlap; tall-tip/barrel and solder-fillet clearances require manual review.',
                            'Component-pad access, probe-body fit and ground topology need separate review.',
                            'An external contact does not expose the ESP internal capture phase.']}, indent=2))
