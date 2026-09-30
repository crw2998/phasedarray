#!/usr/bin/env python3
"""Populate the prose probe plan from the final independent PCB contact audit."""
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
audit = Path(sys.argv[1]).resolve()
destination = here/'PROBE-ACCESS.md'
tail = destination.read_text().split('## Probe loading', 1)[1]
labels = {
    'TP1': 'General switched +5V; use C4 for the buck VIN HF waveform',
    'TP2': 'General buck 3V3; use C6/C7 terminals for local HF ripple',
    'TP3': 'General microphone 1V8 source',
    'TP4': 'Switched microphone +5V',
    'TP7': 'GPIO10 source CLOCK', 'TP8': 'Left fanout CLOCK at U35 input',
    'TP9': 'Right fanout CLOCK at U39 input',
    'TP10': 'ESP receiver DATA0 after its series resistor',
    'TP11': 'ESP receiver DATA1 after its series resistor',
    'TP12': 'ESP receiver DATA2 after its series resistor',
    'TP13': 'ESP receiver DATA3 after its series resistor',
    'TP14': 'Local ESP 3V3', 'TP15': 'Local SD 3V3', 'TP16': 'Local LDO 1V8',
}

def position(row): return ', '.join(f'{x:.3f}'.rstrip('0').rstrip('.') for x in row['at_mm'])
def line(label, row):
    contact = f"{row['ref']}.{row['pad']}"
    ground = row['nearest_ground_contact']
    return f"| {label} | {contact} | ({position(row)}) | {ground}, {row['ground_distance_mm']:.2f} mm |"

rows=[]
for kind in ['controller', 'module']:
    report = json.loads((audit/kind/'probe-access.json').read_text())
    assert not report['signals_with_ground_farther_than_3mm']
    assert not report['contacts_overlapping_component_body_screen']
    assert all(not r['has_paste'] and r['drill_mm']==[0,0] for r in report['contacts'])
    rows += [f'### {kind.title()}', '', '| Measurement | Contact | X/Y, mm | Exposed local GND / center spacing |',
             '|---|---|---|---|']
    if kind=='controller':
        for row in sorted(report['contacts'],key=lambda r:int(r['ref'][2:])):
            if row['net']!='GND': rows.append(line(labels[row['ref']],row))
        for row in report['measurement_coverage']:
            if row['measurement'].startswith('raw_pair'):
                rows.append(line('Raw paired DATA '+row['measurement'][-1]+' at translator; leave DNP resistor absent',row['nearest_contact']))
    else:
        for row in sorted(report['contacts'],key=lambda r:int(r['ref'][2:])):
            if row['net']!='GND': rows.append(line({'TP1':'Mic CLOCK, 1.55 mm from package land',
                'TP2':'Mic-side DATA, 1.55 mm from package land',
                'TP3':'Local microphone 1V8 rail'}[row['ref']],row))
        row=next(r for r in report['measurement_coverage'] if r['measurement']=='data_cable_side')
        rows.append(line('Cable-side DATA; populated R2 land, fine or solder-in tip',row['nearest_contact']))
    rows.append('')

head='''# Oscilloscope access and measurement plan

Controller E2 / module D1 provide contacts for the external waveforms needed for prototype bring-up. The tables below come from the final independent PCB audit. Coordinates use the board's top-view frame, X right and Y down. Assembly maps identify the contact centers even where dense silk labels are displaced.

All signal contacts have exposed copper without paste or holes. New signal pads are Ø0.60 mm; TP20 is a distinct **Ø0.35 mm GND contact** between fixed ESP escapes. It needs a fine or solder-in tip. The package-body screen finds no covered test pads, but it does not establish probe-barrel fit or a full 3D clearance envelope.

## Measurement locations

'''
foot='''The raw DATA resistor signal/GND lands are existing unpopulated 0402 contacts, not added headers. Fitting R67–R70 changes circuit loading; leave them absent for these measurements. Both R2 ends on the module remain accessible. The old module DATA probe spur is removed, and TP1/TP2 sit outside the microphone body.

TP7, TP10–TP12 and TP14 are close to package edges and need fine or solder-in access. For DATA0, TP20 is the nearest small GND contact; C16.2 is an alternative exposed capacitor GND land. Use TP21 for the other ESP DATA contacts as indicated. Contact proximity is an access aid, not proof of sufficiently low loop inductance for every probe geometry.

For buck ripple, probe across the local C6/C7 terminals rather than using a long rail loop. C59's two terminals provide local raw-USB VBUS/GND access beside the ESD protector; C49 provides fused VBUS access at the input switch. For exact mic VDD at the package, C1/C2 and MK1 lands supplement TP3; TP3 is on the feed and is not a package-pin voltage guarantee. Slow power-enable, clock-disable and fault signals can use accessible component lands. SD CLK uses the R58 land; USB uses its existing series-link lands. The acoustic opening, microphone body, fixture datums and support patches remain clear.

'''
destination.write_text(head+'\n'.join(rows)+'\n'+foot+'## Probe loading'+tail)
print(json.dumps({'updated':str(destination),'audit':str(audit)},indent=2))
