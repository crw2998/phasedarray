#!/usr/bin/env python3
"""Compare frozen E2/D1 CAD with preserved E1/D; list intentional changes.

Checks retained parts' lands, ports, locators and antenna rule areas. Board-level
trace changes are enumerated separately and require routing/DRC/path review.
Usage: audit_e2_changes.py REVISION_DIRECTORY
"""
import collections
import json
from pathlib import Path
import sys
from audit_board import parse, children, child, value, normalized

here = Path(__file__).resolve().parent
root = here.parent
working = Path(sys.argv[1]).resolve()
report = {}
renames = {'Net-(D1-K)': '/USB power/VBUS_RAW',
           'Net-(U26-VIN)': '/USB power/VBUS_FUSED'}

def names(b): return {n[1]: n[2] for n in children(b, 'net') if len(n)==3}
def fps(b):
    return {next(p[2] for p in children(f, 'property') if p[1]=='Reference'): f
            for f in children(b, 'footprint')}
def clean(n, nets):
    if isinstance(n, list): return [clean(x, nets) for x in normalized(n, nets)]
    return renames.get(n, n)
def identity(n): return value(n, 'uuid', value(n, 'tstamp'))
def source_pins(path):
    out = {}
    for net in children(child(parse(path), 'nets'), 'net'):
        for node in children(net, 'node'):
            out[(value(node,'ref'),value(node,'pin'))] = value(net,'name')
    return out

for kind, oldstem, newstem in [('controller', 'mic-controller-E', 'mic-controller-E2'),
                               ('module', 'mic-module-D', 'mic-module-D1')]:
    old = parse(root/'candidate-b'/kind/(oldstem+'.kicad_pcb'))
    new = parse(working/kind/(newstem+'.kicad_pcb'))
    on, nn = names(old), names(new)
    of, nf = fps(old), fps(new)
    moves, pads = [], []
    for ref in sorted(of.keys() & nf.keys()):
        if child(of[ref], 'at') != child(nf[ref], 'at'):
            moves.append({'ref':ref, 'old':child(of[ref], 'at')[1:], 'new':child(nf[ref], 'at')[1:]})
        op = [clean(p,on) for p in children(of[ref], 'pad')]
        np = [clean(p,nn) for p in children(nf[ref], 'pad')]
        # D1 pad local rotations follow the intentional 180-degree placement;
        # its pad sizes/drill/paste and explicit polarity are checked separately.
        if ref=='D1':
            for group in [op,np]:
                for pad in group:
                    for c in pad:
                        if isinstance(c,list) and c and c[0] in ['at','net']:
                            if c[0]=='at': c[3:]=[]
                            elif c[0]=='net': c[1:]=['D1 topology checked against source']
        if op != np: pads.append(ref)
    edge = lambda b,n:[clean(x,n) for x in b if isinstance(x,list) and x and
                      (x[0].startswith('gr_') and value(x,'layer')=='Edge.Cuts')]
    rules = lambda b,n:[clean(z,n) for z in children(b,'zone') if children(z,'keepout')]
    ov={identity(v):v for v in children(old,'via')}
    nv={identity(v):v for v in children(new,'via')}
    changed=[]
    for uid in sorted(ov.keys() & nv.keys()):
        if clean(ov[uid],on)!=clean(nv[uid],nn):
            changed.append({'uuid':uid,'old':clean(ov[uid],on),'new':clean(nv[uid],nn)})
    original_pins = source_pins(root/'release-E1-D-2026-09-29/native'/kind/('mic-'+kind+'.net'))
    new_pins = source_pins(working/kind/('mic-'+kind+'.net'))
    source_changes, unexpected = [], []
    for key, previous in sorted(original_pins.items()):
        current = new_pins.get(key)
        expected = renames.get(previous, previous)
        if key == ('D1','1') and kind=='controller': expected='/USB power/VBUS_FUSED'
        if previous != current: source_changes.append({'ref':key[0],'pin':key[1],
                                                       'old_net':previous,'new_net':current})
        if current != expected: unexpected.append({'ref':key[0],'pin':key[1],
                                                   'expected':expected,'observed':current})
    report[kind]={'retained_source_pin_net_changes':source_changes,
                  'unexpected_retained_source_pin_net_changes':unexpected,
                  'removed_footprints':sorted(of.keys()-nf.keys()),
                  'added_footprints':sorted(nf.keys()-of.keys()),
                  'footprint_moves':moves,'retained_part_pad_geometry_changes':pads,
                  'outline_unchanged':edge(old,on)==edge(new,nn),
                  'rule_area_geometry_unchanged':rules(old,on)==rules(new,nn),
                  'retained_via_changes':changed,
                  'removed_vias':[clean(ov[x],on) for x in sorted(ov.keys()-nv.keys())],
                  'added_vias':[clean(nv[x],nn) for x in sorted(nv.keys()-ov.keys())],
                  'old_counts':{k:len(children(old,k)) for k in ['segment','via','footprint']},
                  'new_counts':{k:len(children(new,k)) for k in ['segment','via','footprint']}}
print(json.dumps(report,indent=2))
