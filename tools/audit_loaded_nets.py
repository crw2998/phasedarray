#!/usr/bin/env python3
"""Check that KiCad's load/connectivity processing preserves explicit copper nets.

KiCad can assign a via to the net of connected tracks. That is not sufficient
evidence that the source board intended the same connection or return stitch.
This audit compares serialized net names with the actual loaded objects by UUID.
"""
import json
import sys
import pcbnew
from audit_board import parse, child, children, value

path = sys.argv[1]
source = parse(path)
netnames = {n[1]: n[2] for n in children(source, 'net') if len(n) == 3}
expected = {}
def record(n, kind, label=''):
    net = child(n, 'net')
    if len(net)<2:
        return
    expected[value(n, 'uuid', value(n, 'tstamp'))] = {
        'kind': kind, 'label': label,
        'net': netnames.get(net[1], net[-1]),
    }
    if kind == 'via':
        expected[value(n, 'uuid', value(n, 'tstamp'))]['at_mm'] = [
            float(v) for v in child(n, 'at')[1:3]]
for kind in ['segment', 'arc', 'via']:
    for n in children(source, kind): record(n, kind)
for f in children(source, 'footprint'):
    ref = next(p[2] for p in children(f, 'property') if p[1]=='Reference')
    for p in children(f, 'pad'): record(p, 'pad', ref+'.'+p[1])

board = pcbnew.LoadBoard(path)
observed = {t.m_Uuid.AsString(): t.GetNetname() for t in board.GetTracks()}
observed.update({p.m_Uuid.AsString(): p.GetNetname()
                 for f in board.GetFootprints() for p in f.Pads()})
changes = [{'uuid': u, **r, 'loaded_net': observed.get(u)}
           for u, r in expected.items() if observed.get(u) != r['net']]
print(json.dumps({'board': path, 'method': __doc__,
    'objects_checked': len(expected), 'loaded_net_changes': changes}, indent=2))
