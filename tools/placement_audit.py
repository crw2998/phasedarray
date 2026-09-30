#!/usr/bin/env python3
"""Geometric placement evidence; distances do not establish routed connectivity."""
import json
import math
import sys
import pcbnew


def xy(p):
    return (p.x/1e6, p.y/1e6)


board = pcbnew.LoadBoard(sys.argv[1])
fps = {f.GetReference(): f for f in board.GetFootprints()}
pads = {(r, p.GetNumber()): p for r, f in fps.items() for p in f.Pads() if p.GetNumber()}
ground_vias = [v for v in board.GetTracks()
               if isinstance(v, pcbnew.PCB_VIA) and v.GetNetname() == 'GND']


def ground_distance(p):
    if not ground_vias:
        return None
    return round(min(math.dist(xy(p.GetPosition()), xy(v.GetPosition())) for v in ground_vias), 4)


caps = []
for r, f in fps.items():
    if not r.startswith('C'):
        continue
    cp = list(f.Pads())
    gp = next((p for p in cp if p.GetNetname() == 'GND'), None)
    if gp is None:
        continue
    for p in cp:
        if p.GetNetname() and p.GetNetname() != 'GND':
            caps.append((r, f.GetValue(), p, gp))

power_pins = [('U5','2'), ('J12','4'), ('U1','5'), ('U2','3'), ('U4','1'), ('U26','1'),
              ('U31','1'), ('U31','5'), ('U24','1'), ('U24','10')]
power_pins += [('U'+str(n),'5') for n in range(32,40)]
power_pins += [('U'+str(n),p) for n in range(40,44) for p in ['1','6']]
rows = []
for key in power_pins:
    if key not in pads:
        continue
    p = pads[key]
    eligible = [(math.dist(xy(p.GetPosition()), xy(c.GetPosition())),r,value,c,g)
                for r,value,c,g in caps if c.GetNetname() == p.GetNetname()]
    eligible.sort(key=lambda x:x[0])
    rows.append({'pin': '.'.join(key), 'at_mm':xy(p.GetPosition()), 'rail':p.GetNetname(),
                 'nearest_caps':[{'ref':r,'value':value,'pin_distance_mm':round(dist,4),
                                  'cap_ground_to_nearest_GND_via_mm':ground_distance(g)}
                                 for dist,r,value,c,g in eligible[:3]]})

returns=[]
for v in board.GetTracks():
    if isinstance(v,pcbnew.PCB_VIA) and v.GetNetname() not in ['GND','']:
        returns.append({'net':v.GetNetname(),'at_mm':xy(v.GetPosition()),
                        'nearest_GND_via_mm':ground_distance(v)})
print(json.dumps({'board':sys.argv[1], 'method':__doc__, 'power_pin_placement':rows,
                  'non_ground_via_return_distance':returns},indent=2))
