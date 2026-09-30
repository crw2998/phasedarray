#!/usr/bin/env python3
"""Combine independent controller and module path-length measurements."""
import json
from pathlib import Path
import sys

c = json.loads(Path(sys.argv[1]).read_text())
m = json.loads(Path(sys.argv[2]).read_text())
cp = {r['name']: (r['result'] or {}).get('length_mm') for r in c['paths']}
mp = {r['name']: (r['result'] or {}).get('length_mm') for r in m['paths']}
unresolved = [k for k, v in cp.items() if v is None]
unresolved += [k for k, v in mp.items() if v is None]
clock, data = [], []
def total(*values):
    return None if any(x is None for x in values) else round(sum(values), 6)
for i in range(1, 9):
    clock.append({'port': i, 'total_PCB_mm': total(cp[f'CLOCK source->{i}'],
        cp[f'CLOCK output->{i}'], mp['module clock'])})
    data.append({'port': i, 'total_PCB_mm': total(cp[f'DATA port{i}->AXC'],
        cp[f'DATA AXC{(i+1)//2}->ESP'], mp['module data'])})
sd = [{'name': k, 'length_mm': cp[k],
       'offset_from_CLK_mm': None if cp[k] is None or cp['SD CLK'] is None
           else round(cp[k]-cp['SD CLK'], 6)} for k in cp if k.startswith('SD ')]
usb = [{'connector_orientation': orientation,
        'DP_minus_DN_mm': None if any(cp[k] is None for k in
            [f'USB DP {orientation}', f'USB DN {orientation}']) else
            round(cp[f'USB DP {orientation}']-cp[f'USB DN {orientation}'], 6)}
       for orientation in ['A', 'B']]
print(json.dumps({
    'controller_measurements': sys.argv[1], 'module_measurements': sys.argv[2],
    'unresolved': unresolved, 'clock': clock, 'data': data,
    'PCB_direction_screen_mm': 1/.007,
    'PCB_direction_screen_basis': '1 ns allocation at conservative 7 ps/mm. Includes via depth and resistor pad spans. Excludes IC propagation, harnesses and module-internal routing.',
    'PCB_direction_screen_exceeded': [r for r in clock+data
        if r['total_PCB_mm'] is not None and r['total_PCB_mm']*.007 > 1],
    'SD': sd, 'SD_offsets_exceeding_1_27_mm': [r for r in sd
        if r['offset_from_CLK_mm'] is not None and abs(r['offset_from_CLK_mm']) > 1.27],
    'SD_paths_exceeding_50_8_mm': [r for r in sd
        if r['length_mm'] is not None and r['length_mm'] > 50.8],
    'USB': usb,
    'caveat': 'Routing screen only. Continuous return paths, impedance, lumped loads, waveforms and ESP sampling requirements are separate checks.'
}, indent=2))
